# Rust references by use case

Where the review and hint skills find a link for a concept. Each row maps a use case to two references:

- **The standard library docs** (`https://doc.rust-lang.org/std/`): the API of a type or trait. Link the exact item, such as `Option::take` or `BTreeMap::entry`, not the module.
- **Rust by Example** (`https://doc.rust-lang.org/rust-by-example/`): a short runnable program per concept. Link it when the learner needs to see the idea before using it.

Pick the most specific link for the finding. Use a Rust Book section for the concept itself, a std page for the API, a Rust by Example page for a small working example, a `rustc --explain` entry for a compiler error, and a rustlings folder for practice. A use case missing here still gets a std or Rust by Example link.

## Data, errors and traits

| Use case | std | Rust by Example |
|---|---|---|
| Workspace, crates and modules | — | [Crates][rbe-crates], [Cargo dependencies][rbe-deps], [Visibility][rbe-vis], [File hierarchy][rbe-split] |
| Commands, arguments and exit codes | [`process::ExitCode`][s-exitcode], [`Termination`][s-termination], [`env`][s-env], [`io::IsTerminal`][s-isterm] | [Program arguments][rbe-arg], [Argument parsing][rbe-argmatch], [Child processes][rbe-process] |
| Writing text and JSON output | [`fmt`][s-fmt] (width, alignment), [`fmt::Display`][s-display], [`fmt::Write`][s-fmtwrite], [`io::Write`][s-iowrite] | [Formatted print][rbe-print], [Display][rbe-display], [Formatting][rbe-fmt] |
| Error types and diagnostics | [`error::Error`][s-error], [`Result`][s-result], [`Option`][s-option], [`From`][s-from] | [Error handling][rbe-error], [`?`][rbe-question], [Defining an error type][rbe-errtype], [Wrapping errors][rbe-wrap] |
| Reading files | [`fs`][s-fs], [`Path`][s-path], [`PathBuf`][s-pathbuf], [`io::Read`][s-read], [`AsRef`][s-asref] | [File I/O][rbe-file], [`open`][rbe-open], [Path][rbe-path], [Filesystem operations][rbe-fs] |
| Checked strings (a parsed path, an id) | [`str`][s-str], [`String`][s-string], [`FromStr`][s-fromstr], [`TryFrom`][s-tryfrom], [`char`][s-char] | [Strings][rbe-str], [To and from strings][rbe-convstr], [`TryFrom`][rbe-tryfrom], [New type idiom][rbe-newtype] |
| Traits and trait objects | [`Box<dyn …>`][s-box], [`fmt::Display`][s-display] | [Traits][rbe-trait], [Supertraits][rbe-super], [`dyn`][rbe-dyn], [Bounds][rbe-bounds], [Associated items][rbe-assoc] |
| Recursive walk over a tree | [`Box`][s-box], [`HashSet`][s-hashset] (visited refs), [`mem::replace`][s-replace] | [Borrowing][rbe-borrow], [Lifetimes][rbe-lifetime], [`Box`][rbe-box], [HashSet][rbe-hashset] |
| Rewrites over a collection | [`Iterator`][s-iterator], [`iter`][s-iter], [`Option`][s-option] combinators, [`Cow`][s-cow] | [Iterator trait][rbe-iter], [Closures][rbe-closures], [Higher order functions][rbe-hof], [Iterating over results][rbe-iterresult] |
| Stable order and collision checks | [`collections`][s-collections], [`BTreeMap`][s-btreemap], [`Entry`][s-entry], [`Ord`][s-ord], [slice sorting][s-slice] | [HashMap][rbe-hash], [Vectors][rbe-vec], [Derive][rbe-derive] |
| Arena and typed ids | [`Vec`][s-vec], [`ops::Index`][s-index], [`NonZero`][s-nonzero], [`PhantomData`][s-phantom], [`Hash`][s-hash] | [New type idiom][rbe-newtype], [Phantom type parameters][rbe-phantom] |

## Runtime

| Use case | std | Rust by Example |
|---|---|---|
| A state machine over plain types | [`mem::take`][s-take], [`mem::replace`][s-replace], [`Option`][s-option], [`Result`][s-result] | [Enums][rbe-enum], [Structures][rbe-structs], [`match`][rbe-match], [`let`-`else`][rbe-letelse], [`if let`][rbe-iflet] |
| Merging configuration | [`env::var`][s-envvar], [`Option`][s-option] (`or`, `or_else`), [`From`][s-from] | [`Option` combinators][rbe-optmap], [`From` and `Into`][rbe-from], [`impl Trait`][rbe-impltrait] |
| Building strings and request bodies | [`str`][s-str], [`fmt::Write`][s-fmtwrite], [`Cow`][s-cow] | [Strings][rbe-str], [Move semantics][rbe-move] |
| Retries, timeouts and paging | [`Duration`][s-duration], [`Instant`][s-instant] | [Iterator trait][rbe-iter] |
| Shared state across threads | [`Arc`][s-arc], [`OnceLock`][s-oncelock], [`mpsc`][s-mpsc]; tokio and reqwest have their own docs | [`Arc`][rbe-arc], [Threads][rbe-threads], [Channels][rbe-channels], [`Rc`][rbe-rc] |
| Building for `wasm32-wasip1` | — | [`cfg`][rbe-cfg] |

## Tests and docs

| Use case | std | Rust by Example |
|---|---|---|
| Unit tests in their own files | — | [Unit testing][rbe-unit], [Dev dependencies][rbe-devdeps] |
| Reading the prepared tests | — | [Integration testing][rbe-integration] |
| Doc comments on the public API | — | [Documentation][rbe-doc], [Documentation testing][rbe-doctest] |

[s-exitcode]: https://doc.rust-lang.org/std/process/struct.ExitCode.html
[s-termination]: https://doc.rust-lang.org/std/process/trait.Termination.html
[s-env]: https://doc.rust-lang.org/std/env/index.html
[s-envvar]: https://doc.rust-lang.org/std/env/fn.var.html
[s-isterm]: https://doc.rust-lang.org/std/io/trait.IsTerminal.html
[s-fmt]: https://doc.rust-lang.org/std/fmt/index.html
[s-display]: https://doc.rust-lang.org/std/fmt/trait.Display.html
[s-fmtwrite]: https://doc.rust-lang.org/std/fmt/trait.Write.html
[s-iowrite]: https://doc.rust-lang.org/std/io/trait.Write.html
[s-read]: https://doc.rust-lang.org/std/io/trait.Read.html
[s-error]: https://doc.rust-lang.org/std/error/trait.Error.html
[s-result]: https://doc.rust-lang.org/std/result/index.html
[s-option]: https://doc.rust-lang.org/std/option/index.html
[s-from]: https://doc.rust-lang.org/std/convert/trait.From.html
[s-tryfrom]: https://doc.rust-lang.org/std/convert/trait.TryFrom.html
[s-asref]: https://doc.rust-lang.org/std/convert/trait.AsRef.html
[s-fs]: https://doc.rust-lang.org/std/fs/index.html
[s-path]: https://doc.rust-lang.org/std/path/struct.Path.html
[s-pathbuf]: https://doc.rust-lang.org/std/path/struct.PathBuf.html
[s-str]: https://doc.rust-lang.org/std/primitive.str.html
[s-string]: https://doc.rust-lang.org/std/string/struct.String.html
[s-fromstr]: https://doc.rust-lang.org/std/str/trait.FromStr.html
[s-char]: https://doc.rust-lang.org/std/primitive.char.html
[s-box]: https://doc.rust-lang.org/std/boxed/struct.Box.html
[s-hashset]: https://doc.rust-lang.org/std/collections/struct.HashSet.html
[s-replace]: https://doc.rust-lang.org/std/mem/fn.replace.html
[s-take]: https://doc.rust-lang.org/std/mem/fn.take.html
[s-iterator]: https://doc.rust-lang.org/std/iter/trait.Iterator.html
[s-iter]: https://doc.rust-lang.org/std/iter/index.html
[s-cow]: https://doc.rust-lang.org/std/borrow/enum.Cow.html
[s-collections]: https://doc.rust-lang.org/std/collections/index.html
[s-btreemap]: https://doc.rust-lang.org/std/collections/struct.BTreeMap.html
[s-entry]: https://doc.rust-lang.org/std/collections/btree_map/enum.Entry.html
[s-ord]: https://doc.rust-lang.org/std/cmp/trait.Ord.html
[s-slice]: https://doc.rust-lang.org/std/primitive.slice.html
[s-vec]: https://doc.rust-lang.org/std/vec/struct.Vec.html
[s-index]: https://doc.rust-lang.org/std/ops/trait.Index.html
[s-nonzero]: https://doc.rust-lang.org/std/num/struct.NonZero.html
[s-phantom]: https://doc.rust-lang.org/std/marker/struct.PhantomData.html
[s-hash]: https://doc.rust-lang.org/std/hash/trait.Hash.html
[s-duration]: https://doc.rust-lang.org/std/time/struct.Duration.html
[s-instant]: https://doc.rust-lang.org/std/time/struct.Instant.html
[s-arc]: https://doc.rust-lang.org/std/sync/struct.Arc.html
[s-oncelock]: https://doc.rust-lang.org/std/sync/struct.OnceLock.html
[s-mpsc]: https://doc.rust-lang.org/std/sync/mpsc/index.html
[rbe-crates]: https://doc.rust-lang.org/rust-by-example/crates.html
[rbe-deps]: https://doc.rust-lang.org/rust-by-example/cargo/deps.html
[rbe-vis]: https://doc.rust-lang.org/rust-by-example/mod/visibility.html
[rbe-split]: https://doc.rust-lang.org/rust-by-example/mod/split.html
[rbe-arg]: https://doc.rust-lang.org/rust-by-example/std_misc/arg.html
[rbe-argmatch]: https://doc.rust-lang.org/rust-by-example/std_misc/arg/matching.html
[rbe-process]: https://doc.rust-lang.org/rust-by-example/std_misc/process.html
[rbe-print]: https://doc.rust-lang.org/rust-by-example/hello/print.html
[rbe-display]: https://doc.rust-lang.org/rust-by-example/hello/print/print_display.html
[rbe-fmt]: https://doc.rust-lang.org/rust-by-example/hello/print/fmt.html
[rbe-error]: https://doc.rust-lang.org/rust-by-example/error.html
[rbe-question]: https://doc.rust-lang.org/rust-by-example/error/result/enter_question_mark.html
[rbe-errtype]: https://doc.rust-lang.org/rust-by-example/error/multiple_error_types/define_error_type.html
[rbe-wrap]: https://doc.rust-lang.org/rust-by-example/error/multiple_error_types/wrap_error.html
[rbe-file]: https://doc.rust-lang.org/rust-by-example/std_misc/file.html
[rbe-open]: https://doc.rust-lang.org/rust-by-example/std_misc/file/open.html
[rbe-path]: https://doc.rust-lang.org/rust-by-example/std_misc/path.html
[rbe-fs]: https://doc.rust-lang.org/rust-by-example/std_misc/fs.html
[rbe-str]: https://doc.rust-lang.org/rust-by-example/std/str.html
[rbe-convstr]: https://doc.rust-lang.org/rust-by-example/conversion/string.html
[rbe-tryfrom]: https://doc.rust-lang.org/rust-by-example/conversion/try_from_try_into.html
[rbe-from]: https://doc.rust-lang.org/rust-by-example/conversion/from_into.html
[rbe-newtype]: https://doc.rust-lang.org/rust-by-example/generics/new_types.html
[rbe-trait]: https://doc.rust-lang.org/rust-by-example/trait.html
[rbe-super]: https://doc.rust-lang.org/rust-by-example/trait/supertraits.html
[rbe-dyn]: https://doc.rust-lang.org/rust-by-example/trait/dyn.html
[rbe-derive]: https://doc.rust-lang.org/rust-by-example/trait/derive.html
[rbe-impltrait]: https://doc.rust-lang.org/rust-by-example/trait/impl_trait.html
[rbe-bounds]: https://doc.rust-lang.org/rust-by-example/generics/bounds.html
[rbe-assoc]: https://doc.rust-lang.org/rust-by-example/generics/assoc_items.html
[rbe-phantom]: https://doc.rust-lang.org/rust-by-example/generics/phantom.html
[rbe-borrow]: https://doc.rust-lang.org/rust-by-example/scope/borrow.html
[rbe-move]: https://doc.rust-lang.org/rust-by-example/scope/move.html
[rbe-lifetime]: https://doc.rust-lang.org/rust-by-example/scope/lifetime.html
[rbe-box]: https://doc.rust-lang.org/rust-by-example/std/box.html
[rbe-rc]: https://doc.rust-lang.org/rust-by-example/std/rc.html
[rbe-arc]: https://doc.rust-lang.org/rust-by-example/std/arc.html
[rbe-hash]: https://doc.rust-lang.org/rust-by-example/std/hash.html
[rbe-hashset]: https://doc.rust-lang.org/rust-by-example/std/hash/hashset.html
[rbe-vec]: https://doc.rust-lang.org/rust-by-example/std/vec.html
[rbe-iter]: https://doc.rust-lang.org/rust-by-example/trait/iter.html
[rbe-closures]: https://doc.rust-lang.org/rust-by-example/fn/closures.html
[rbe-hof]: https://doc.rust-lang.org/rust-by-example/fn/hof.html
[rbe-iterresult]: https://doc.rust-lang.org/rust-by-example/error/iter_result.html
[rbe-optmap]: https://doc.rust-lang.org/rust-by-example/error/option_unwrap/map.html
[rbe-enum]: https://doc.rust-lang.org/rust-by-example/custom_types/enum.html
[rbe-structs]: https://doc.rust-lang.org/rust-by-example/custom_types/structs.html
[rbe-match]: https://doc.rust-lang.org/rust-by-example/flow_control/match.html
[rbe-letelse]: https://doc.rust-lang.org/rust-by-example/flow_control/let_else.html
[rbe-iflet]: https://doc.rust-lang.org/rust-by-example/flow_control/if_let.html
[rbe-threads]: https://doc.rust-lang.org/rust-by-example/std_misc/threads.html
[rbe-channels]: https://doc.rust-lang.org/rust-by-example/std_misc/channels.html
[rbe-cfg]: https://doc.rust-lang.org/rust-by-example/attribute/cfg.html
[rbe-unit]: https://doc.rust-lang.org/rust-by-example/testing/unit_testing.html
[rbe-devdeps]: https://doc.rust-lang.org/rust-by-example/testing/dev_dependencies.html
[rbe-integration]: https://doc.rust-lang.org/rust-by-example/testing/integration_testing.html
[rbe-doc]: https://doc.rust-lang.org/rust-by-example/meta/doc.html
[rbe-doctest]: https://doc.rust-lang.org/rust-by-example/testing/doc_testing.html
