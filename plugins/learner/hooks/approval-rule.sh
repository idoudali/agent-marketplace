# shellcheck shell=bash disable=SC2034 # the scripts that source it read these
# What counts as an approving review, and what an agent is told instead.
# Sourced by guard-approval.sh (the PreToolUse hook) and bin/gh (the
# shim), so the two guards never disagree.

# An approving event in a REST field (`event=APPROVE`), a JSON body
# (`"event": "APPROVE"`) or a GraphQL query (`event: APPROVE`). Either quote
# may wrap the key or the value: the shell drops them before gh sends the field.
approve_event="[\"']?event[\"']?[[:space:]]*[:=][[:space:]]*[\"']?APPROVE"

no_approval="approving a PR is the owner's call. Post the review with event"
no_approval+=" COMMENT and say in its body whether you would approve."
