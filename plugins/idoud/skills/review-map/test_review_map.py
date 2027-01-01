"""Tests for review_map.py: path globs, the Rust scanner, diff parsing,
the changed-function list, the test classification, the map of a git
repo and the outputs."""
import contextlib
import io
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import review_map as rm  # noqa: E402

# A git hook (pre-commit) exports these for the outer repo; the temporary
# repos must not inherit them.
for name in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE"):
    os.environ.pop(name, None)


def tests_of(src: str) -> list:
    return [i for i in rm.scan_items(src) if i.is_test]


class GlobTest(unittest.TestCase):
    def test_double_star_spans_directories_and_star_stays_in_one(self):
        """`**/` matches zero or more directories; `*` never crosses `/`."""
        self.assertTrue(rm.is_test_path("tests.rs", ["**/tests.rs"]))
        self.assertTrue(rm.is_test_path("a/b/tests.rs", ["**/tests.rs"]))
        self.assertTrue(rm.is_test_path("crates/x/tests/it.rs", ["crates/*/tests/**"]))
        self.assertFalse(rm.is_test_path("crates/x/y/tests/it.rs", ["crates/*/tests/**"]))
        self.assertFalse(rm.is_test_path("src/contests.rs", ["**/tests.rs"]))

    def test_default_globs_cover_the_usual_rust_test_files(self):
        """The defaults catch `tests/`, `tests.rs`, `*_test.rs` and snapshots,
        and leave ordinary code alone."""
        d = rm.DEFAULT_TEST_PATHS
        for path in ("tests/cli.rs", "src/foo/tests.rs", "src/foo_test.rs",
                     "src/snapshots/a__b.snap", "src/test_support.rs"):
            self.assertTrue(rm.is_test_path(path, d), path)
        self.assertFalse(rm.is_test_path("src/foo.rs", d))


class RoleTest(unittest.TestCase):
    def test_entry_points_are_wiring_and_non_rust_is_other(self):
        """`main.rs`, `bin/` and `cli` files are wiring; other Rust,
        command modules included (they can hold the logic), is logic;
        docs or config come last."""
        self.assertEqual(rm.role("src/cache.rs"), "logic")
        self.assertEqual(rm.role("src/cmd/run.rs"), "logic")
        self.assertEqual(rm.role("src/commands/run.rs"), "logic")
        self.assertEqual(rm.role("src/main.rs"), "wiring")
        self.assertEqual(rm.role("src/bin/tool.rs"), "wiring")
        self.assertEqual(rm.role("src/cli.rs"), "wiring")
        self.assertEqual(rm.role("docs/x.md"), "other")


class MaskTest(unittest.TestCase):
    def test_braces_in_strings_chars_and_comments_are_blanked(self):
        """Braces inside literals and comments must not count as blocks;
        lifetimes are left as they are."""
        src = ('fn f<\'a>(x: &\'a str) { let s = "{"; let c = \'{\'; '
               "// }\n /* { /* } */ } */ let r = r#\"}\"#; }")
        masked = rm.mask(src)
        self.assertEqual(len(masked), len(src))
        self.assertEqual(masked.count("{"), 1)
        self.assertEqual(masked.count("}"), 1)
        self.assertIn("'a", masked)

    def test_escaped_quote_does_not_end_a_string(self):
        """`\\"` inside a string and `'\\''` stay inside their literals."""
        masked = rm.mask('let s = "a\\"}"; let c = \'\\\'\'; fn g() {}')
        self.assertEqual(masked.count("}"), 1)


class ScanTest(unittest.TestCase):
    SRC = '''
use super::*;

/// Adds one.
pub fn inc(x: u8) -> u8 {
    fn inner() {}
    x + 1
}

impl<T> Holder<T> {
    fn get(&self) -> &T { &self.0 }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// One more than zero
    /// is one.
    #[test]
    fn inc_adds_one() {
        assert_eq!(inc(0), 1, "{}", "}");
        check_it(inc(1));
    }

    #[tokio::test]
    #[ignore = "slow"]
    async fn slow_one() {
        insta::assert_snapshot!("named", render());
    }
}
'''

    def test_items_have_names_lines_docs_and_attributes(self):
        """Each function with a body is one item; a nested `fn` is part of
        its parent's body."""
        items = {i.qual: i for i in rm.scan_items(self.SRC)}
        self.assertEqual(set(items), {"inc", "Holder::get", "tests::inc_adds_one",
                                      "tests::slow_one"})
        self.assertEqual(items["inc"].doc, "Adds one.")
        self.assertEqual(items["inc"].start, 4)
        self.assertEqual(items["inc"].line, 5)
        self.assertEqual(items["inc"].end, 8)
        self.assertFalse(items["inc"].is_test)
        self.assertEqual(items["tests::inc_adds_one"].doc,
                         "One more than zero is one.")

    def test_test_attributes_and_assertions_are_found(self):
        """`#[test]` and `#[tokio::test]` mark tests; assertion macros are
        kept whole, normalized, with the snapshot name."""
        t = {i.name: i for i in tests_of(self.SRC)}
        self.assertEqual(set(t), {"inc_adds_one", "slow_one"})
        self.assertEqual(t["inc_adds_one"].asserts,
                         ['assert_eq!(inc(0), 1, "{}", "}")'])
        self.assertIn('#[ignore = "slow"]', t["slow_one"].attrs)
        self.assertEqual(t["slow_one"].snap_names, ["named"])

    def test_test_attribute_is_the_last_path_segment(self):
        """Every test attribute form marks a test; `#[rstest::fixture]`,
        whose path only starts with a test name, does not."""
        for attr in ("#[test]", "#[tokio::test(flavor = \"multi_thread\")]",
                     "#[test_log::test]", "#[rstest]", "#[rstest::rstest]",
                     "#[test_case(1)]", "#[test_case::test_case(1)]"):
            [i] = rm.scan_items(f"{attr}\nfn t() {{}}")
            self.assertTrue(i.is_test, attr)
        [fixture] = rm.scan_items("#[rstest::fixture]\nfn db() -> u8 { 1 }")
        self.assertFalse(fixture.is_test)

    def test_assert_helpers_count_as_assertions(self):
        """A call to an `assert_*` helper is an assertion line."""
        [t] = tests_of("#[test]\nfn t() { assert_kept(&run, 1); }")
        self.assertEqual(t.asserts, ["assert_kept(&run, 1)"])
        self.assertEqual(rm.helper_call(t.asserts[0]), "assert_kept")
        self.assertIsNone(rm.helper_call("assert_eq!(a, b)"))

    def test_semicolon_inside_an_attribute_keeps_the_attribute(self):
        """A `;` inside `#[test_case(...)]` does not cut the attribute, so
        the function is a test with its attributes and doc."""
        [t] = rm.scan_items('/// Adds.\n#[test_case(1, 2 ; "one")]\n'
                            "fn adds(a: u8, b: u8) { assert_eq!(a + 1, b); }")
        self.assertTrue(t.is_test)
        self.assertEqual(t.attrs, ['#[test_case(1, 2 ; "one")]'])
        self.assertEqual(t.doc, "Adds.")

    def test_arrow_in_impl_generics_keeps_the_type_name(self):
        """A `Fn() -> u8` bound in an impl's generics does not end them,
        so the method is named after the impl's type."""
        [i] = rm.scan_items("impl<F: Fn() -> u8> Runner<F> {\n"
                            "    fn run(&self) {}\n}\n")
        self.assertEqual(i.qual, "Runner::run")

    def test_higher_ranked_bound_in_a_where_clause_keeps_the_type_name(self):
        """`for<'a>` in an impl's `where` clause is a bound, not `Trait for
        Type`: an inherent impl names its method after the type, and a
        trait impl keeps its trait."""
        where = " where F: for<'a> Fn(&'a u8) {\n    fn run(&self) {}\n}\n"
        [i] = rm.scan_items("impl<F> Runner<F>" + where)
        self.assertEqual(i.qual, "Runner::run")
        [t] = rm.scan_items("impl<F> Tr for Runner<F>" + where)
        self.assertEqual(t.qual, "<Runner as Tr>::run")

    def test_impl_trait_argument_is_not_a_container(self):
        """`impl Trait` in an argument does not swallow the next item."""
        items = rm.scan_items("fn a(x: impl AsRef<str>) {}\nfn b() {}")
        self.assertEqual([i.qual for i in items], ["a", "b"])


DIFF = """diff --git a/src/a.rs b/src/a.rs
index 1..2 100644
--- a/src/a.rs
+++ b/src/a.rs
@@ -2,3 +2,4 @@ fn f() {
 one
-two
+deux
+trois
 four
diff --git a/src/old.rs b/src/new.rs
similarity index 90%
rename from src/old.rs
rename to src/new.rs
diff --git a/tests/n.rs b/tests/n.rs
new file mode 100644
--- /dev/null
+++ b/tests/n.rs
@@ -0,0 +1 @@
+x
"""


class DiffTest(unittest.TestCase):
    def test_changed_lines_and_file_status(self):
        """Line numbers on each side, renames and new files are read from
        the diff."""
        a, r, n = rm.parse_diff(DIFF)
        self.assertEqual((a.path, a.status, a.added, a.removed),
                         ("src/a.rs", "M", {3, 4}, {3}))
        self.assertEqual((r.old_path, r.path, r.status), ("src/old.rs", "src/new.rs", "R"))
        self.assertEqual((n.status, n.added), ("A", {1}))
        self.assertEqual(a.hunks[0]["lines"][1], ["-", 3, None, "two"])

    def test_quoted_paths_are_unquoted(self):
        """git quotes a path with non-ASCII or special characters; the
        parser reads it back instead of failing."""
        [d] = rm.parse_diff(
            'diff --git "a/src/sp ace/\\303\\251.rs" "b/src/sp ace/\\303\\251.rs"\n'
            "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n")
        self.assertEqual((d.old_path, d.path), ("src/sp ace/é.rs", "src/sp ace/é.rs"))
        [r] = rm.parse_diff(
            'diff --git a/old.rs "b/n\\"ew.rs"\nsimilarity index 90%\n'
            'rename from old.rs\nrename to "n\\"ew.rs"\n')
        self.assertEqual((r.old_path, r.path, r.status), ("old.rs", 'n"ew.rs', "R"))

    def test_only_a_newline_ends_a_line(self):
        """A U+2028 or form feed inside a source line does not split it, so
        the change after it keeps its line number."""
        [d] = rm.parse_diff(
            "diff --git a/a.rs b/a.rs\n--- a/a.rs\n+++ b/a.rs\n"
            "@@ -1,3 +1,3 @@\n let s = \"x\u2028 y\";\n f();\x0c g();\n"
            "-a\n+b\n")
        self.assertEqual((d.added, d.removed), ({3}, {3}))


class ChangedFunctionsTest(unittest.TestCase):
    BASE = "fn keep() {\n    1\n}\nfn edit() {\n    2\n}\nfn gone() {\n    3\n}\n"
    HEAD = "fn keep() {\n    1\n}\nfn edit() {\n    22\n}\nfn new() {\n    4\n}\n"

    def test_added_changed_and_removed_functions(self):
        """A function is changed when a changed line is in its span, added
        or removed when it exists on one side only; untouched ones are not
        listed."""
        got = rm.changed_functions(rm.scan_items(self.BASE), rm.scan_items(self.HEAD),
                                   added={5, 7, 8, 9}, removed={5, 7, 8, 9})
        self.assertEqual([(f["kind"], f["name"]) for f in got],
                         [("changed", "edit"), ("added", "new"), ("removed", "gone")])

    def test_functions_of_two_trait_impls_of_one_type_are_told_apart(self):
        """Each `From` impl of one type names its own `from`, so a change
        to the first one is listed even when the last one is unchanged."""
        src = ("impl From<&A> for K {\n    fn from(a: &A) -> K { K }\n}\n"
               "impl From<&B> for K {\n    fn from(b: &B) -> K { K }\n}\n")
        head = src.replace("K { K }", "K { K::new() }", 1)
        self.assertEqual([i.qual for i in rm.scan_items(src)],
                         ["<K as From<&A>>::from", "<K as From<&B>>::from"])
        got = rm.changed_functions(rm.scan_items(src), rm.scan_items(head),
                                   added={2}, removed={2})
        self.assertEqual([(f["kind"], f["name"]) for f in got],
                         [("changed", "<K as From<&A>>::from")])

    def test_cfg_gated_functions_of_one_name_are_each_kept(self):
        """Two functions of one name, gated by `cfg`, pair by order, so a
        change to the first is listed."""
        src = "#[cfg(unix)]\nfn home() {\n    1\n}\n#[cfg(windows)]\nfn home() {\n    2\n}\n"
        got = rm.changed_functions(rm.scan_items(src),
                                   rm.scan_items(src.replace("1", "11")),
                                   added={3}, removed={3})
        self.assertEqual([(f["kind"], f["name"], f["line"]) for f in got],
                         [("changed", "home", 2)])

    def test_test_functions_are_not_code(self):
        """Inline tests are left to the test table."""
        src = "#[test]\nfn t() {\n    x\n}\n"
        self.assertEqual(rm.changed_functions([], rm.scan_items(src), {2}, set()), [])

    CODE_WITH_TESTS = ("fn f() {\n    1\n}\n\n#[cfg(test)]\nmod tests {\n"
                       "    fn fixture() -> u8 {\n        1\n    }\n}\n")

    def test_functions_of_a_cfg_test_module_are_not_code(self):
        """A fixture in an inline `cfg(test)` module is test code, so its
        change lists no code function."""
        head = self.CODE_WITH_TESTS.replace("        1", "        2")
        got = rm.changed_functions(rm.scan_items(self.CODE_WITH_TESTS),
                                   rm.scan_items(head), added={8}, removed={8})
        self.assertEqual(got, [])

    def test_code_diff_leaves_out_cfg_test_module_hunks(self):
        """A hunk that only changes a `cfg(test)` module is left out of the
        code diff, with its lines; a hunk that changes code stays."""
        _, spans = rm.scan_file(self.CODE_WITH_TESTS)
        self.assertEqual(spans, [(5, 10)])
        [d] = rm.parse_diff(
            "diff --git a/src/a.rs b/src/a.rs\n--- a/src/a.rs\n+++ b/src/a.rs\n"
            "@@ -1,3 +1,3 @@\n fn f() {\n-    1\n+    3\n }\n"
            "@@ -7,3 +7,3 @@ mod tests {\n     fn fixture() -> u8 {\n"
            "-        1\n+        2\n     }\n")
        code = rm.without_test_modules(d, spans, spans)
        self.assertEqual((code.added, code.removed), ({2}, {2}))
        self.assertEqual([h["header"][:14] for h in code.hunks], ["@@ -1,3 +1,3 @"])


def items(src: str) -> list:
    return tests_of(src)


class ClassifyTest(unittest.TestCase):
    def run_classify(self, base_src, head_src, snaps=(), helpers=None):
        rows = rm.classify({"t.rs": items(base_src)}, {"t.rs": items(head_src)},
                           list(snaps), helpers)
        return {r["name"]: r for r in rows}

    def test_added_removed_and_unchanged(self):
        """A test on one side only is added or removed; an identical test
        gets no row."""
        rows = self.run_classify(
            "#[test]\nfn same() { assert!(a); }\n#[test]\nfn old() { assert!(b); }",
            "#[test]\nfn same() { assert!(a); }\n#[test]\nfn new() { assert!(c); }")
        self.assertEqual({k: r["status"] for k, r in rows.items()},
                         {"new": "added", "old": "removed"})

    def test_same_body_under_a_new_name_is_moved(self):
        """A renamed test with an unchanged body is moved, not added and
        removed."""
        rows = self.run_classify("#[test]\nfn a() { assert!(x); }",
                                 "#[test]\nfn b() { assert!(x); }")
        self.assertEqual(rows["b"]["status"], "moved")
        self.assertEqual(rows["b"]["moved_from"], "t.rs::a")

    def test_renamed_test_that_gains_ignore_is_switched_off(self):
        """A rename does not hide that the test was turned off: the row is
        switched off and says where the test came from."""
        rows = self.run_classify("#[test]\nfn old_name() { assert!(x); }",
                                 "#[test]\n#[ignore]\nfn new_name() { assert!(x); }")
        self.assertEqual(rows["new_name"]["status"], "switched off")
        self.assertEqual(rows["new_name"]["moved_from"], "t.rs::old_name")
        self.assertEqual(rows["new_name"]["attrs_added"], ["#[ignore]"])

    def test_changed_assertion_is_meaning_changed(self):
        """A changed expected value changes what the test checks."""
        rows = self.run_classify("#[test]\nfn a() { assert_eq!(f(), 1); }",
                                 "#[test]\nfn a() { assert_eq!(f(), 2); }")
        self.assertEqual(rows["a"]["status"], "meaning changed")
        self.assertEqual(rows["a"]["asserts_removed"], ["assert_eq!(f(), 1)"])
        self.assertEqual(rows["a"]["asserts_added"], ["assert_eq!(f(), 2)"])

    def test_dropping_one_of_two_identical_assertions_is_meaning_changed(self):
        """Removing the second of two identical assertions removes a check,
        so the row is meaning changed with that assertion as removed."""
        rows = self.run_classify(
            "#[test]\nfn a() { assert!(ok()); mutate(); assert!(ok()); }",
            "#[test]\nfn a() { assert!(ok()); mutate(); }")
        self.assertEqual(rows["a"]["status"], "meaning changed")
        self.assertEqual(rows["a"]["asserts_removed"], ["assert!(ok())"])
        self.assertEqual(rows["a"]["asserts_added"], [])

    def test_gaining_ignore_is_switched_off(self):
        """`#[ignore]` added to a test turns it off."""
        rows = self.run_classify("#[test]\nfn a() { assert!(x); }",
                                 "#[test]\n#[ignore]\nfn a() { assert!(x); }")
        self.assertEqual(rows["a"]["status"], "switched off")

    def test_changed_case_attribute_is_meaning_changed(self):
        """A changed `#[case]` changes the test's inputs, so the row is
        meaning changed with the attribute before and after."""
        rows = self.run_classify(
            "#[rstest]\n#[case(1, 2)]\nfn a(#[case] x: u8, #[case] y: u8) { assert_eq!(x + 1, y); }",
            "#[rstest]\n#[case(1, 3)]\nfn a(#[case] x: u8, #[case] y: u8) { assert_eq!(x + 1, y); }")
        self.assertEqual(rows["a"]["status"], "meaning changed")
        self.assertEqual(rows["a"]["attrs_removed"], ["#[case(1, 2)]"])
        self.assertEqual(rows["a"]["attrs_added"], ["#[case(1, 3)]"])

    def test_changed_should_panic_message_is_meaning_changed(self):
        """A new `expected` message in `should_panic` changes what the test
        checks; the test was not switched off."""
        rows = self.run_classify(
            '#[test]\n#[should_panic(expected = "a")]\nfn a() { f(); }',
            '#[test]\n#[should_panic(expected = "b")]\nfn a() { f(); }')
        self.assertEqual(rows["a"]["status"], "meaning changed")

    def test_ignore_in_a_case_name_does_not_switch_a_test(self):
        """A test case whose name says `ignore` or `should_panic` is an
        input: adding or removing it changes the test's meaning, it does
        not switch the test off or on."""
        one = '#[test_case("B" ; "plain")]\n'
        for extra in ('#[test_case("A" ; "ignore case")]\n',
                      '#[test_case("A" ; "should_panic case")]\n'):
            body = "fn a(s: &str) { assert!(f(s)); }"
            added = self.run_classify(one + body, one + extra + body)
            self.assertEqual(added["a"]["status"], "meaning changed", extra)
            removed = self.run_classify(one + extra + body, one + body)
            self.assertEqual(removed["a"]["status"], "meaning changed", extra)

    def test_losing_ignore_is_switched_on(self):
        """A test that loses `#[ignore]` runs again: a row of its own."""
        rows = self.run_classify('#[test]\n#[ignore = "slow"]\nfn a() { assert!(x); }',
                                 "#[test]\nfn a() { assert!(x); }")
        self.assertEqual(rows["a"]["status"], "switched on")
        self.assertEqual(rows["a"]["attrs_removed"], ['#[ignore = "slow"]'])

    def test_setup_change_is_body_only_and_doc_change_doc_only(self):
        """Same assertions with other setup is body only; only the `///`
        text changing is doc only."""
        rows = self.run_classify(
            "/// A.\n#[test]\nfn a() { let x = 1; assert!(x); }\n"
            "/// B.\n#[test]\nfn b() { assert!(y); }",
            "/// A.\n#[test]\nfn a() { let x = 2; assert!(x); }\n"
            "/// B, reworded.\n#[test]\nfn b() { assert!(y); }")
        self.assertEqual(rows["a"]["status"], "body only")
        self.assertEqual(rows["b"]["status"], "doc only")
        self.assertEqual(rows["b"]["doc_before"], "B.")

    def test_changed_snapshot_is_meaning_changed(self):
        """A changed `.snap` named after the test changes its meaning even
        when the code of the test is unchanged."""
        src = "#[test]\nfn test_lists() { let x = 1; assert_snapshot!(x); }"
        rows = self.run_classify(src, src.replace("1", "2"),
                                 snaps=["src/snapshots/crate__t__lists.snap"])
        self.assertEqual(rows["test_lists"]["status"], "meaning changed")

    def test_removed_test_claims_its_deleted_snapshot(self):
        """A test removed with its `.snap` lists that snapshot, so it is not
        reported as a snapshot whose test is not in the diff."""
        rows = self.run_classify(
            "#[test]\nfn lists() { assert_snapshot!(x); }", "",
            snaps=["src/snapshots/crate__t__lists.snap"])
        self.assertEqual(rows["lists"]["status"], "removed")
        self.assertEqual(rows["lists"]["snapshots"],
                         ["src/snapshots/crate__t__lists.snap"])

    def test_snapshot_of_another_module_is_not_claimed(self):
        """A snapshot names the test's module: `help` in `run.rs`'s `mod
        tests` claims `…__run__tests__help.snap`, not another module's."""
        [t] = tests_of("mod tests {\n#[test]\nfn help() { assert_snapshot!(x); }\n}")
        self.assertTrue(rm.snap_matches(
            "src/snapshots/crate__cli__run__tests__help.snap", t, "src/cli/run.rs"))
        self.assertFalse(rm.snap_matches(
            "src/snapshots/crate__cli__list__tests__help.snap", t, "src/cli/run.rs"))
        self.assertTrue(rm.snap_matches(
            "tests/snapshots/cli__help-2.snap", rm.scan_items(
                "#[test]\nfn help() { assert_snapshot!(x); }")[0], "tests/cli.rs"))

    def test_assertions_moved_into_a_helper(self):
        """Macros replaced by a call to a helper the change defines are
        listed as moved, with the helper's assertions to compare."""
        helper = rm.scan_items("fn assert_ok(r: &R) { assert_eq!(r.code, 0); }")[0]
        rows = self.run_classify("#[test]\nfn a() { assert_eq!(r.code, 0); }",
                                 "#[test]\nfn a() { assert_ok(&r); }",
                                 helpers={"assert_ok": helper})
        self.assertEqual(rows["a"]["status"], "assertions moved")
        self.assertEqual(rows["a"]["helper_asserts"],
                         {"assert_ok": ["assert_eq!(r.code, 0)"]})

    def test_only_helpers_the_change_adds_or_edits_count(self):
        """A helper the diff does not touch is not one the assertions moved
        into; an added one and one edited by a removal only are."""
        base = rm.scan_items("fn assert_old() {\n    1\n}\n"
                             "fn assert_edit() {\n    a();\n    b();\n}\n")
        head = rm.scan_items("fn assert_old() {\n    1\n}\n"
                             "fn assert_edit() {\n    a();\n}\n"
                             "fn assert_new() {\n    2\n}\n")
        got = rm.changed_helpers(base, head, added={7, 8, 9}, removed={6})
        self.assertEqual(sorted(got), ["assert_edit", "assert_new"])

    def test_problems_come_first(self):
        """Removed and switched-off tests are listed before added ones."""
        rows = rm.classify(
            {"t.rs": items("#[test]\nfn z() { assert!(q); }\n#[test]\nfn y() { assert!(p); }")},
            {"t.rs": items("#[test]\nfn a() { assert!(r); }\n#[test]\n#[ignore]\nfn y() { assert!(p); }")},
            [])
        self.assertEqual([r["status"] for r in rows],
                         ["removed", "switched off", "added"])


# The git fixture of the tests that need a real repo; test_review_evidence
# imports these functions (not a TestCase, which unittest would run twice).
def git(repo: str, *args: str) -> str:
    """Run git in `repo` as a fixed test identity; its output, stripped."""
    return subprocess.run(["git", "-C", repo, "-c", "user.name=t",
                           "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                           *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(repo: str, files: dict) -> str:
    """Write `files` (path to text or bytes), commit them, and return the
    commit's sha."""
    for path, content in files.items():
        p = pathlib.Path(repo, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode()
        p.write_bytes(content)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "c")
    return git(repo, "rev-parse", "HEAD")


class BuildMapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name

    def build(self, base: dict, head: dict, config=()) -> dict:
        git(self.repo, "init", "-q")
        for key, value in config:
            git(self.repo, "config", key, value)
        commit(self.repo, base)
        git(self.repo, "tag", "base")
        commit(self.repo, head)
        return rm.build_map(self.repo, "base", "HEAD", rm.DEFAULT_TEST_PATHS)

    def test_user_diff_settings_do_not_change_the_parsed_diff(self):
        """With `diff.noprefix` and `diff.external` set in the repo, the
        map still lists the changed file and its changed function."""
        m = self.build({"src/lib.rs": "fn a() {\n    1\n}\n"},
                       {"src/lib.rs": "fn a() {\n    2\n}\n"},
                       config=[("diff.noprefix", "true"),
                               ("diff.external", "true")])
        [f] = m["code"]
        self.assertEqual(f["path"], "src/lib.rs")
        self.assertEqual([(g["kind"], g["name"]) for g in f["functions"]],
                         [("changed", "a")])

    def test_blank_context_lines_keep_line_numbers(self):
        """With `diff.suppressBlankEmpty` set, a blank context line still
        counts, so a change after it names its own function."""
        src = "fn a() {\n    1\n}\n\nfn b() {\n    1\n}\n"
        m = self.build({"src/lib.rs": src},
                       {"src/lib.rs": src.replace("fn b()", "fn b(x: u8)")},
                       config=[("diff.suppressBlankEmpty", "true")])
        [f] = m["code"]
        self.assertEqual([g["name"] for g in f["functions"]], ["b"])

    def test_run_from_a_subdirectory_maps_the_whole_repo(self):
        """With `diff.relative` set, a map run from a subdirectory still
        lists a changed file outside it."""
        self.build({"src/lib.rs": "fn a() {}\n", "docs/x.md": "x\n"},
                   {"src/lib.rs": "fn a() { 1; }\n", "docs/x.md": "x\n"},
                   config=[("diff.relative", "true")])
        m = rm.build_map(str(pathlib.Path(self.repo, "docs")), "base", "HEAD",
                         rm.DEFAULT_TEST_PATHS)
        self.assertEqual([f["path"] for f in m["code"]], ["src/lib.rs"])

    def test_submodule_bump_maps_as_its_own_file(self):
        """With `diff.submodule=log` set, a submodule bump is still listed
        as its own changed file and the file before it keeps its lines."""
        git(self.repo, "init", "-q")
        git(self.repo, "config", "diff.submodule", "log")
        sha = commit(self.repo, {"src/lib.rs": "fn a() {\n    1\n}\n"})
        # An empty directory is an unpopulated submodule: `add -A` keeps
        # the gitlink.
        pathlib.Path(self.repo, "vendor/sub").mkdir(parents=True)
        git(self.repo, "update-index", "--add", "--cacheinfo",
            f"160000,{sha},vendor/sub")
        git(self.repo, "commit", "-q", "-m", "c")
        git(self.repo, "tag", "base")
        commit(self.repo, {"src/lib.rs": "fn a() {\n    2\n}\n"})
        git(self.repo, "update-index", "--cacheinfo",
            f"160000,{'1' * 40},vendor/sub")
        git(self.repo, "commit", "-q", "-m", "c")
        m = rm.build_map(self.repo, "base", "HEAD", rm.DEFAULT_TEST_PATHS)
        self.assertEqual([(f["path"], f["plus"], f["minus"])
                          for f in m["code"]],
                         [("src/lib.rs", 1, 1), ("vendor/sub", 1, 1)])

    def test_textconv_driver_does_not_shift_line_numbers(self):
        """With a textconv driver that drops a file's first line, a change
        on the second line still names the function on that line."""
        src = "fn a() {}\nfn b() { 1 }\n"
        git(self.repo, "init", "-q")
        git(self.repo, "config", "diff.strip.textconv", "sed 1d")
        pathlib.Path(self.repo, ".git/info").mkdir(exist_ok=True)
        pathlib.Path(self.repo, ".git/info/attributes").write_text(
            "*.rs diff=strip\n")
        commit(self.repo, {"src/lib.rs": src})
        git(self.repo, "tag", "base")
        commit(self.repo, {"src/lib.rs": src.replace("{ 1 }", "{ 2 }")})
        m = rm.build_map(self.repo, "base", "HEAD", rm.DEFAULT_TEST_PATHS)
        [f] = m["code"]
        self.assertEqual([g["name"] for g in f["functions"]], ["b"])

    def test_cfg_test_module_lines_count_as_test_lines(self):
        """A change only inside an inline `cfg(test)` module lists no code
        file; its lines count with the test files."""
        src = ("fn f() {}\n#[cfg(test)]\nmod tests {\n"
               "    fn fixture() -> u8 {\n        1\n    }\n}\n")
        m = self.build({"src/lib.rs": src},
                       {"src/lib.rs": src.replace("        1", "        2")})
        self.assertEqual(m["code"], [])
        self.assertEqual([(f["path"], f["plus"], f["minus"])
                          for f in m["test_files"]], [("src/lib.rs", 1, 1)])

    def test_cfg_test_module_helper_takes_moved_assertions(self):
        """A test of an inline `cfg(test)` module that hands its assertion
        to a helper the change adds there has its assertions moved."""
        base = ("fn f() -> u8 { 1 }\n#[cfg(test)]\nmod tests {\n"
                "    #[test]\n    fn t() {\n        assert_eq!(f(), 1);\n"
                "    }\n}\n")
        head = base.replace("assert_eq!(f(), 1);", "assert_one(f());").replace(
            "mod tests {\n", "mod tests {\n    fn assert_one(x: u8) {\n"
            "        assert_eq!(x, 1);\n    }\n")
        m = self.build({"src/lib.rs": base}, {"src/lib.rs": head})
        [t] = m["tests"]
        self.assertEqual((t["name"], t["status"]),
                         ("tests::t", "assertions moved"))
        self.assertEqual(t["helper_asserts"],
                         {"assert_one": ["assert_eq!(x, 1)"]})

    def test_file_that_is_not_utf8_does_not_stop_the_map(self):
        """A changed Latin-1 file is listed like any other file, instead of
        the run stopping on a decode error."""
        m = self.build({"src/data.txt": b"caf\xe9\n"},
                       {"src/data.txt": b"caf\xe9 2\n"})
        self.assertEqual([(f["path"], f["plus"], f["minus"]) for f in m["code"]],
                         [("src/data.txt", 1, 1)])


class RenderTest(unittest.TestCase):
    MAP: dict = {
        "title": "#1 demo", "pr_url": "https://github.com/o/r/pull/1",
        "base": "a" * 40, "head": "b" * 40, "test_paths": ["**/tests.rs"],
        "code": [{"path": "src/a.rs", "old_path": "src/a.rs", "status": "M",
                  "plus": 1, "minus": 0, "role": "logic", "binary": False,
                  "link": rm.file_anchor("https://github.com/o/r/pull/1", "src/a.rs"),
                  "functions": [{"kind": "changed", "name": "f", "line": 2}],
                  "hunks": [{"header": "@@ -1 +1,2 @@", "lines": [["+", None, 2, "<x>"]]}]}],
        "test_files": [{"path": "src/a/tests.rs", "plus": 3, "minus": 0}],
        "tests": [{"status": "added", "path": "src/a/tests.rs", "name": "f_works",
                   "line": 1, "doc": "f works.", "link": None,
                   "asserts_added": ["assert!(f())"], "body": "{ assert!(f()) }"}],
        "snapshots": [],
    }

    def test_page_lists_code_then_tests_and_escapes_source(self):
        """The page links the code file on the PR, escapes diff text, and
        shows the test with its `///` text."""
        page = rm.render_html(self.MAP)
        self.assertLess(page.index("src/a.rs"), page.index("f_works"))
        self.assertIn("&lt;x&gt;", page)
        self.assertIn("/files#diff-", page)
        self.assertIn("f works.", page)
        self.assertIn("<title>Review map #1 demo</title>", page)

    def test_markdown_summary_has_both_sections(self):
        """The Markdown names the changed function and the added test."""
        md = rm.render_md(self.MAP)
        self.assertIn("changed `f`", md)
        self.assertIn("| added | `src/a/tests.rs` `f_works` | f works. |", md)

    def test_pipe_in_source_text_does_not_split_a_markdown_row(self):
        """A `|` in a `///` comment or a path is escaped, so each row keeps
        its columns."""
        m = {**self.MAP,
             "code": [{**self.MAP["code"][0], "path": "src/a|b.rs"}],
             "tests": [{**self.MAP["tests"][0], "doc": "x | y"}]}
        md = rm.render_md(m)
        self.assertIn("| `src/a\\|b.rs` |", md)
        self.assertIn("| x \\| y |", md)


class CommandLineTest(unittest.TestCase):
    def test_cargo_args_help_says_to_join_a_single_flag_with_equals(self):
        """argparse reads `--cargo-args --locked` as two options, so the
        help shows the `=` form and says to use it for a single flag."""
        out = io.StringIO()
        # Wide enough that argparse does not wrap inside a flag.
        with mock.patch.dict(os.environ, {"COLUMNS": "1000"}), \
                contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit):
            rm.main(["--help"])
        text = " ".join(out.getvalue().split())
        self.assertIn("--cargo-args='--all-features --locked'", text)
        self.assertIn("use = when it is a single flag", text)


class ModulePathTest(unittest.TestCase):
    def test_unit_test_files_name_their_module(self):
        """A file under `src/` is a module path; `mod.rs`, `lib.rs` and
        `main.rs` are their directory's module."""
        self.assertEqual(rm.module_path("crates/a/src/cmd/run/tests.rs"),
                         (None, "cmd::run::tests"))
        self.assertEqual(rm.module_path("src/tests.rs"), (None, "tests"))
        self.assertEqual(rm.module_path("src/cli/mod.rs"), (None, "cli"))
        self.assertEqual(rm.module_path("src/lib.rs"), (None, ""))

    def test_integration_tests_name_their_binary(self):
        """`tests/x.rs` is the root of binary `x`; `tests/x/y.rs` a module
        of it."""
        self.assertEqual(rm.module_path("crates/a/tests/cli.rs"), ("cli", ""))
        self.assertEqual(rm.module_path("tests/cli/parse.rs"), ("cli", "parse"))

    def test_bench_and_example_files_name_their_binary(self):
        """`benches/x.rs` and `examples/x.rs` are the root of binary `x`,
        like `tests/x.rs`."""
        self.assertEqual(rm.module_path("benches/speed.rs"), ("speed", ""))
        self.assertEqual(rm.module_path("crates/a/examples/demo/main.rs"),
                         ("demo", ""))

    def test_bin_files_name_their_binary(self):
        """`src/bin/tool.rs` and `src/bin/tool/main.rs` are the root of
        binary `tool`; `src/bin/tool/cli.rs` a module of it."""
        self.assertEqual(rm.module_path("crates/a/src/bin/tool.rs"),
                         ("tool", ""))
        self.assertEqual(rm.module_path("src/bin/tool/main.rs"), ("tool", ""))
        self.assertEqual(rm.module_path("src/bin/tool/cli.rs"), ("tool", "cli"))


TESTED = {"state": "tested", "tests": ["src/a/tests.rs::f_works"]}
UNTESTED = {"state": "untested", "tests": []}


def covered_map() -> dict:
    """A map whose coverage run marked line 2 of `src/a.rs` tested and
    line 3 untested; line 1 is a context line no report instruments."""
    m = {**RenderTest.MAP, "code": [{
        **RenderTest.MAP["code"][0], "plus": 2, "minus": 1, "added": [2, 3],
        "hunks": [{"header": "@@ -1,2 +1,4 @@", "lines": [
            [" ", 1, 1, "fn f() {"], ["+", None, 2, "a();"],
            ["+", None, 3, "b();"], ["-", 2, None, "old();"],
            [" ", 3, 4, "}"]]}]}],
         "coverage": {"selected": [{}], "errors": {},
                      "uncovered": {"src/a.rs": [3]}}}
    rm.add_line_coverage(m["code"], {"src/a.rs": {
        "2": TESTED, "3": UNTESTED, "4": TESTED}})
    return m


def unmeasured_map() -> dict:
    """`covered_map` as it reads when no selected test produced a coverage
    report: nothing is known about any line."""
    m = covered_map()
    m["coverage"]["uncovered"] = None
    rm.add_line_coverage(m["code"], {"src/a.rs": None})
    return m


class LineCoverageTest(unittest.TestCase):
    def test_count_is_over_instrumented_changed_lines(self):
        """A code file gets its per-line states and counts only its changed
        lines that a report instruments; a context line does not count."""
        [f] = covered_map()["code"]
        self.assertEqual(f["line_coverage"]["4"], TESTED)
        self.assertEqual((f["changed_tested"], f["changed_instrumented"]), (1, 2))

    def test_short_test_name_drops_the_path(self):
        """A test key reads as `module::name`, the module path of its file
        with the crate's directories dropped."""
        self.assertEqual(rm.short_test("crates/x/src/cache/tests.rs::works"),
                         "cache::tests::works")
        self.assertEqual(rm.short_test("src/cache.rs::tests::works"),
                         "cache::tests::works")
        self.assertEqual(rm.short_test("src/cli/mod.rs::tests::parses"),
                         "cli::tests::parses")
        self.assertEqual(rm.short_test("crates/x/tests/cli_tests/run.rs::ok"),
                         "run::ok")

    def test_short_test_name_keeps_the_whole_module_path(self):
        """A unit test in a module nested under `src/` keeps every module
        segment, so a command test does not read as a unit test of the
        module it is named after."""
        self.assertEqual(
            rm.short_test("crates/app/src/cli_tests/spec_cache.rs::"
                          "a_linked_specs_dir_is_no_cache_for_run"),
            "cli_tests::spec_cache::a_linked_specs_dir_is_no_cache_for_run")

    def test_diff_marks_each_line_and_names_the_tests(self):
        """With coverage, a tested line shows its test count, which opens
        (by keyboard, tap or click, no hover needed) to the short test
        names; an untested line is marked with text a screen reader reads;
        a line no report instruments has no mark; each head line has an
        anchor; and the legend does not ask for hover."""
        page = rm.render_html(covered_map())
        self.assertIn('id="L-src-a-rs-2"', page)
        self.assertIn('<td class="cov cov-tested"><details><summary '
                      'aria-label="Run by 1 selected test"', page)
        self.assertIn('>✓1</summary><ul><li>a::tests::f_works</li></ul>'
                      '</details></td>', page)
        self.assertNotIn("src/a/tests.rs::f_works", page)
        self.assertIn('class="cov cov-untested"', page)
        self.assertIn('✗<span class="sr">', page)
        self.assertEqual(page.count('class="cov cov-'), 3)
        self.assertNotIn("hover", rm.COVERAGE_LEGEND)

    def test_open_test_name_list_stays_in_flow(self):
        """The open list of test names is not positioned out of the row,
        so the diff box (which scrolls and clips) grows to hold it."""
        page = rm.render_html(covered_map())
        _, rule = page.split(".diff td.cov details ul {", 1)
        rule = rule.split("}", 1)[0]
        self.assertNotIn("position", rule)
        self.assertIn("margin: 2px 0", rule)

    def test_page_gives_count_legend_and_untested_filter(self):
        """The file summary says how many changed lines a test ran, a legend
        states the limit, and the hunk with an untested line can be shown
        alone."""
        page = rm.render_html(covered_map())
        self.assertIn("1 of 2 changed lines tested", page)
        self.assertIn("not that it asserts", page)
        self.assertIn("only hunks with untested lines", page)
        self.assertIn('<tbody class="hunk" data-untested>', page)

    def test_filter_is_offered_only_when_a_changed_line_is_untested(self):
        """With every instrumented changed line tested, the page says so in
        place of the filter, which would hide every hunk, and has no filter
        script; with no marked line at all (no changed Rust file in a
        report) it has no legend either, and says why."""
        m = covered_map()
        m["coverage"]["uncovered"] = {}
        page = rm.render_html(m)
        self.assertIn("every instrumented changed line is tested", page)
        self.assertNotIn("only-untested", page)
        self.assertIn('class="cov-legend"', page)
        m["code"] = [{**m["code"][0], "path": "README.md",
                      "line_coverage": None}]
        page = rm.render_html(m)
        for part in ('class="cov-legend"', "only-untested",
                     "changed line is tested"):
            self.assertNotIn(part, page)
        self.assertIn("No changed line is in a coverage report", page)

    def test_filter_reads_changed_lines_as_the_count_does(self):
        """In a hunk that adds a tested code line and an untested `+` line
        of an inline `cfg(test)` module (not a changed line of the code
        file), the hunk is not marked untested, as the count reads the
        file fully tested."""
        hunks = [{"header": "@@", "lines": [["+", None, 2, "a();"],
                                            ["+", None, 3, "fn helper() {}"]]}]
        lines = {"2": TESTED, "3": UNTESTED}
        self.assertNotIn("data-untested",
                         rm._diff_table(hunks, "src/a.rs", lines, {2}))
        self.assertIn("data-untested",
                      rm._diff_table(hunks, "src/a.rs", lines, {2, 3}))

    def test_legend_says_when_selected_tests_did_not_run(self):
        """When selected tests did not run, the legend says how many and
        that a line only they run reads ✗; with none, it says nothing of
        it."""
        m = covered_map()
        self.assertNotIn("did not run (see Evidence)", rm.render_html(m))
        m["coverage"]["errors"] = {
            k: {"reason": "does not build", "log": ""}
            for k in ("src/a/tests.rs::x", "src/a/tests.rs::y")}
        self.assertIn("2 selected tests did not run (see Evidence), so a "
                      "line only they run reads ✗.", rm.render_html(m))

    def test_evidence_ranges_link_to_their_first_line(self):
        """Each range in the list of untested changed lines links to its
        first line in the diff."""
        m = covered_map()
        m["coverage"]["uncovered"] = {"src/a.rs": [3, 4, 7]}
        page = rm.render_html(m)
        self.assertIn('<a href="#L-src-a-rs-3">3–4</a>', page)
        self.assertIn('<a href="#L-src-a-rs-7">7</a>', page)

    def test_markdown_gives_count_and_untested_ranges(self):
        """The Markdown code table gives each file's tested count and its
        untested changed lines."""
        md = rm.render_md(covered_map())
        self.assertIn("| Tested |", md)
        self.assertIn("1 of 2 changed lines tested; untested 3 |", md)

    def test_filter_and_count_consider_changed_lines_only(self):
        """A context line keeps its mark, but an untested context line
        neither counts against the file nor makes its hunk one the
        untested filter shows."""
        m = covered_map()
        rm.add_line_coverage(m["code"], {"src/a.rs": {
            "1": UNTESTED, "2": TESTED, "3": TESTED}})
        [f] = m["code"]
        self.assertEqual((f["changed_tested"], f["changed_instrumented"]), (2, 2))
        page = rm.render_html(m)
        self.assertIn('class="cov cov-untested"', page)
        self.assertIn('<tbody class="hunk">', page)
        self.assertNotIn('<tbody class="hunk" data-untested>', page)

    def test_no_coverage_report_marks_no_line(self):
        """When no selected test produced a report, no line gets a mark,
        each file says its lines are not measured instead of a count, and
        there is no filter to hide hunks by."""
        m = unmeasured_map()
        [f] = m["code"]
        self.assertEqual((f["line_coverage"], f["changed_tested"],
                          f["changed_instrumented"]), (None, None, None))
        page = rm.render_html(m)
        self.assertNotIn('class="cov cov-', page)
        self.assertNotIn("changed lines tested", page)
        self.assertNotIn("only-untested", page)
        self.assertIn("lines not measured", page)
        self.assertIn("| lines not measured |", rm.render_md(m))

    def test_without_coverage_the_page_is_unchanged(self):
        """Without a coverage run the diff keeps its three columns and the
        page carries no mark, anchor, count, legend or filter."""
        hunks = [{"header": "@@ -1 +1,2 @@",
                  "lines": [[" ", 1, 1, "a"], ["+", None, 2, "<b>"]]}]
        self.assertEqual(
            rm._diff_table(hunks),
            '<div class="diff"><table><tr class="hh"><td class="n"></td>'
            '<td class="n"></td><td class="t">@@ -1 +1,2 @@</td></tr>'
            '<tr class="ctx"><td class="n">1</td><td class="n">1</td>'
            '<td class="t"> a</td></tr><tr class="add"><td class="n"></td>'
            '<td class="n">2</td><td class="t">+&lt;b&gt;</td></tr>'
            '</table></div>')
        page = rm.render_html(RenderTest.MAP)
        for part in ('class="cov', 'id="L-', "changed lines tested",
                     "cov-legend", "only-untested", 'class="hunk"'):
            self.assertNotIn(part, page)
        self.assertNotIn("| Tested |", rm.render_md(RenderTest.MAP))


def comment_map(tests: list) -> dict:
    """RenderTest's map with these test rows."""
    return {**RenderTest.MAP, "tests": tests}


def make_row(status: str, name: str, path: str = "src/a/tests.rs",
             **extra) -> dict:
    return {"status": status, "path": path, "name": name, "line": 3,
            "doc": f"{name} holds.", "link": None, **extra}


class CommentTest(unittest.TestCase):
    PROBLEMS = [
        make_row("removed", "old_rule", asserts_removed=["assert!(old())"]),
        make_row("meaning changed", "rule_kept",
                 asserts_removed=["assert_eq!(a, 1)"],
                 asserts_added=["assert_eq!(a, 2)"]),
    ]

    def test_comment_starts_with_its_marker_and_opens_closed(self):
        """The comment's first line is the marker a tool finds it by, and
        the whole map sits in one `<details>` that starts closed."""
        lines = rm.render_comment(comment_map(self.PROBLEMS)).splitlines()
        self.assertEqual(lines[0], "<!-- review-map -->")
        self.assertEqual(lines[1], "<details>")
        self.assertTrue(lines[2].startswith("<summary><b>Review map</b>"))

    def test_summary_line_gives_the_problem_counts_first(self):
        """Closed, the comment still says what the PR does to the tests:
        the problem counts first, after a warning sign, then the rest."""
        tests = self.PROBLEMS + [make_row("added", "new_rule")]
        summary = rm.render_comment(comment_map(tests)).splitlines()[2]
        self.assertIn("<code>aaaaaaa..bbbbbbb</code>", summary)
        self.assertIn("1 code file (+1 −0)", summary)
        self.assertIn("3 tests: ⚠ 1 removed, 1 meaning changed · 1 added",
                      summary)

    def test_no_warning_without_a_problem_test(self):
        """A map with no removed, switched-off or changed test carries no
        warning sign and no section of tests to check."""
        text = rm.render_comment(RenderTest.MAP)
        self.assertNotIn("⚠", text)
        self.assertIn("1 test: 1 added", text)
        self.assertNotIn("Tests to check", text)

    def test_problem_tests_are_open_with_their_assertions(self):
        """The problem tests sit in the one open section, each with its
        assertions before and after; the code and the other tests sit in
        closed sections after it."""
        tests = self.PROBLEMS + [make_row("added", "new_rule")]
        text = rm.render_comment(comment_map(tests))
        self.assertEqual(text.count("<details open>"), 1)
        problems = text.index("<details open>\n<summary>⚠ Tests to check (2)")
        code = text.index("<details>\n<summary>Code (1 file)</summary>")
        other = text.index("<details>\n<summary>Other tests (1)</summary>")
        self.assertLess(problems, code)
        self.assertLess(code, other)
        self.assertIn("- **removed** `old_rule` · `src/a/tests.rs:3`", text)
        self.assertIn("  ```diff\n  - assert_eq!(a, 1)\n  + assert_eq!(a, 2)\n"
                      "  ```", text)
        self.assertIn("| [`src/a.rs`](https://github.com/o/r/pull/1/files#diff-",
                      text)
        self.assertIn("| logic | +1 −0 | changed `f` |", text)
        self.assertLess(other, text.index("- **added** `new_rule`"))

    def test_a_test_links_to_its_line_on_the_pr(self):
        """A test with a link on the PR's Files page links its name."""
        row = make_row("added", "linked", link="https://x/files#diff-1R3")
        text = rm.render_comment(comment_map([row]))
        self.assertIn("[`linked`](https://x/files#diff-1R3)", text)

    def test_a_long_section_is_split_by_test_file(self):
        """A section of more than ten tests lists them in one closed
        `<details>` per test file, so opening it does not fill the page."""
        tests = [make_row("added", f"t{i}", path=f"src/{i % 2}/tests.rs")
                 for i in range(11)]
        text = rm.render_comment(comment_map(tests))
        self.assertIn("<details>\n<summary><code>src/0/tests.rs</code> (6)"
                      "</summary>", text)
        self.assertIn("<details>\n<summary><code>src/1/tests.rs</code> (5)"
                      "</summary>", text)
        short = rm.render_comment(comment_map(tests[:10]))
        self.assertNotIn("<summary><code>src/0/tests.rs</code>", short)

    def test_angle_brackets_in_doc_text_are_escaped_outside_code(self):
        """`///` text keeps `Vec<String>` visible and cannot close a
        `<details>`; inside a code span it is left as written."""
        row = make_row("added", "x", doc="A Vec<String> stays; `Vec<u8>` too.")
        text = rm.render_comment(comment_map([row]))
        self.assertIn("A Vec&lt;String&gt; stays; `Vec<u8>` too.", text)

    def test_a_double_backtick_span_is_left_as_written(self):
        """A code span opened by two backticks keeps its `<` and `>`, which
        GitHub would show as entities; text after an unclosed run is
        still escaped."""
        row = make_row("added", "x", doc="``Vec<u8>`` holds bytes; ``` a<b")
        text = rm.render_comment(comment_map([row]))
        self.assertIn("``Vec<u8>`` holds bytes; ``` a&lt;b", text)

    def test_a_leading_marker_in_doc_text_stays_text(self):
        """`///` text that starts like a heading or a list item stays a
        line of text under its test."""
        for doc, shown in (("# Panics when empty.", "\\# Panics when empty."),
                           ("- one", "\\- one"), ("1. one", "1\\. one")):
            text = rm.render_comment(comment_map([make_row("added", "x", doc=doc)]))
            self.assertIn(f"\n  {shown}\n", text)

    def test_assertions_with_backticks_get_a_longer_fence(self):
        """An assertion that holds a code fence cannot end its block."""
        row = make_row("removed", "x", asserts_removed=['assert_eq!(s, "```")'])
        text = rm.render_comment(comment_map([row]))
        self.assertIn('  ````diff\n  - assert_eq!(s, "```")\n  ````', text)

    def test_a_comment_over_the_limit_drops_detail_until_it_fits(self):
        """Over the limit, the other tests become a count, then the
        assertion blocks go, then the code table, then problem tests are
        cut from the end; each step says what was left out and that the
        page has it."""
        # Tests, assertions and code long enough that each is longer than
        # the note replacing it, as in a map that reaches the limit.
        long = [f"assert_eq!(parse({i}), {'x' * 80})" for i in range(3)]
        doc = "A rule holds for every input it is given. " * 5
        problems = [make_row("removed", "old_rule", asserts_removed=long,
                             doc=doc),
                    make_row("meaning changed", "rule_kept", doc=doc,
                             asserts_removed=long, asserts_added=long[:1])]
        tests = problems + [make_row("added", f"t{i}") for i in range(5)]
        code = [{**RenderTest.MAP["code"][0], "path": f"src/m{i}.rs",
                 "functions": [{"kind": "changed", "name": f"f{j}", "line": j}
                               for j in range(5)]} for i in range(5)]
        m = {**comment_map(tests), "code": code}
        full = rm.render_comment(m)
        no_other = rm.render_comment(m, limit=len(full) - 1)
        self.assertLess(len(no_other), len(full))
        self.assertNotIn("- **added**", no_other)
        self.assertIn("Left out to fit GitHub's comment limit", no_other)
        self.assertIn("```diff", no_other)
        no_asserts = rm.render_comment(m, limit=len(no_other) - 1)
        self.assertNotIn("```diff", no_asserts)
        self.assertIn("- **removed** `old_rule`", no_asserts)
        no_code = rm.render_comment(m, limit=len(no_asserts) - 1)
        self.assertNotIn("src/m0.rs", no_code)
        self.assertIn("- **meaning changed** `rule_kept`", no_code)
        cut = rm.render_comment(m, limit=len(no_code) - 1)
        self.assertLessEqual(len(cut), len(no_code) - 1)
        self.assertIn("- **removed** `old_rule`", cut)
        self.assertNotIn("`rule_kept`", cut)
        self.assertIn("the review map page has the other 1 problem test.", cut)

    def test_an_attribute_with_backticks_keeps_its_code_span(self):
        """An attribute that holds backticks gets a longer fence, so it
        cannot end its code span early."""
        row = make_row("switched off", "x", attrs_added=['#[ignore = "`slow`"]'])
        text = rm.render_comment(comment_map([row]))
        self.assertIn('  gained ``#[ignore = "`slow`"]``', text)

    def test_evidence_is_escaped_and_dropped_last(self):
        """Evidence text is escaped like `///` text, so a generic type
        shows; a comment over the limit drops it after the code table."""
        part = rm.EvidencePart(heading="Missed mutants",
                               items=[("replace f -> Result<Vec<u8>, E>", "")])
        with mock.patch.object(rm, "_evidence_parts", return_value=[part]):
            m = comment_map(self.PROBLEMS)
            full = rm.render_comment(m)
            self.assertIn("- replace f -&gt; Result&lt;Vec&lt;u8&gt;, E&gt;", full)
            no_code = rm._comment(m, level=3)
            self.assertIn("Missed mutants", no_code)
            dropped = rm.render_comment(m, limit=len(no_code) - 1)
        self.assertNotIn("Missed mutants", dropped)
        self.assertIn("has the evidence.", dropped)

    def test_a_snapshot_whose_test_is_not_in_the_diff_is_listed(self):
        """A changed snapshot whose test the diff does not touch is listed
        under the other tests and counted in that section's title; when
        the comment drops that list, the note covers it too."""
        snap = {"path": "src/snapshots/a.snap", "claimed": False}
        m = {**comment_map(self.PROBLEMS), "snapshots": [snap]}
        text = rm.render_comment(m)
        self.assertIn("<summary>Other tests (0) and 1 snapshot</summary>", text)
        self.assertIn("- `src/snapshots/a.snap`", text)
        dropped = rm._comment(m, level=1)
        self.assertNotIn("a.snap", dropped)
        self.assertIn("the review map page has this list.", dropped)

    def test_comment_option_writes_the_comment(self):
        """`--comment -` prints the comment."""
        out = io.StringIO()
        with mock.patch.object(rm, "build_map", return_value=RenderTest.MAP), \
                contextlib.redirect_stdout(out):
            rm.main(["--comment", "-"])
        self.assertTrue(out.getvalue().startswith("<!-- review-map -->\n"))


class TimeoutTest(unittest.TestCase):
    def run_pr(self, hung):
        """(exit code, stderr, limit) of `--pr 7` when the command that
        holds `hung` runs over its limit; `gh` answers otherwise."""
        limits = []

        def fake(cmd, **kwargs):
            if hung in cmd:
                limits.append(kwargs.get("timeout"))
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return subprocess.CompletedProcess(
                cmd, 0, '{"url": "u", "title": "t", "baseRefName": "main",'
                ' "headRefOid": "abc"}', "")

        err = io.StringIO()
        with mock.patch("subprocess.run", fake), \
                contextlib.redirect_stderr(err):
            code = rm.main(["--pr", "7"])
        return code, err.getvalue(), limits

    def test_hung_gh_call_builds_no_map(self):
        """A `gh` call over its 30 s limit exits 1 and names the command."""
        code, err, limits = self.run_pr("gh")
        self.assertEqual((code, limits), (1, [30]))
        self.assertIn("gh pr view 7", err)

    def test_hung_fetch_builds_no_map(self):
        """A `git fetch` over its 120 s limit exits 1 and names the
        command."""
        code, err, limits = self.run_pr("fetch")
        self.assertEqual((code, limits), (1, [120]))
        self.assertIn("git -C . fetch -q origin main refs/pull/7/head", err)


if __name__ == "__main__":
    unittest.main()
