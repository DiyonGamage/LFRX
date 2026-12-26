# Security and data handling

LFRX runs commands as your current OS user. Only work on repositories you trust. A model can be influenced by text inside a repository or by tool output. Inspect each proposed command, including scripts it calls. Use a separate VM or a disposable account for unfamiliar code. A Git worktree separates edits but shares Git metadata and grants normal host access.

* Approval is on by default. Press Enter to stop. Never use `--auto` with untrusted content. A verification command can execute code changed during a run. Test success only describes that command's exit status.
* In focused mode the model selects no shell command or destination. A verification command can import and execute model-written code. Run it only in a trusted or disposable environment. The source guard detects changes at checkpoints. It provides no access control, isolation or rollback. A full-file rewrite can remove comments, attributes or other metadata.
* `--include` shares file contents. `--protect` records a local snapshot for comparison. A shell command can still read and print protected files. ECC review sends the task, selected context, passed check commands and either the original and new target or recent command evidence to the same provider. Treat the review as fallible. LFRX installs no global ECC hooks.
* The live agent check sends only a built-in example. It compares the result as text without executing the model's code. With `--wait`, the same prompt can be resent once to OpenCode after a quota delay. Cancel if you no longer want to send it.
* In hosted mode the provider receives the issue, the verification command and the history needed for inference, including shell output and potentially source code. Check OpenCode's current data handling terms before sending sensitive content. LFRX uses the installed OpenCode user configuration. Keep it and any provider plugins trustworthy.
* The OpenCode service binds to loopback with a random password. Requests reject redirects. Shell commands inherit a restricted set of environment variables. They can still read user files, use the network and access credentials stored on your machine.
* Reports are opt-in and can contain diffs, reviewer findings and command output. Best-effort masking cannot identify every secret. Inspect reports and terminal captures before sharing. There is no LFRX analytics service.
* Interruptions can leave edits or child processes on disk or running. Review the working tree after stopping. Use foreground commands. Shut down any services you started.
* Verify the release checksum. The supplied executable is unsigned. Keep the entire extracted directory in a trusted location. Build from reviewed sources if your organization requires it.

Report security issues privately to the repository maintainer with a minimal reproduction and version numbers. Remove credentials and source code from logs.
