# Create and reopen a project in the studio

## Outcome

The operator creates a Trellis Studio project in the local web studio, leaves, and returns to find the project exactly where they left it. The project has an empty Main and an Integration conversation ready for the next feature. This is the foundation every later feature builds on.

## Behavior

- Starting the studio serves the web application on the local machine only. The operator opens it in a browser.
- With no project open, the operator can create a project in a local directory they choose or open an existing project. Only one project is open at a time. The operator chooses a directory by typing its path, with a suggested default location. The studio offers no folder browser.
- A project is a local Git repository, including its working files. Opening a project means opening that repository. Committed files carry the versioned state, while generated outputs and the studio's own files stay in the working directory. A new project has zero accepted revisions, so Main shows as empty ("Main · empty"), and it has an Integration conversation with no messages.
- A Trellis project is a Git repository root that holds a Trellis marker file, committed in the project's initial commit when it is created. A Git repository without the marker is not a Trellis project and is refused. Adopting an existing repository is outside this feature.
- The studio records the last open project in a small per-user file under `~/.trellis`, outside any project. Starting the studio with a project path opens that project and takes precedence over the record. Without a path, the root address opens the recorded project.
- The workspace uses the laptop layout from the Round 2 boards: a collapsible project sidebar listing Integration, a central workspace showing the empty Main state, and a collapsible conversation panel. The conversation panel shows its empty thread and does not yet answer messages.
- Closing the browser, and stopping and restarting the studio, leaves the project unchanged. Reopening the studio returns to the project and to the last location the operator viewed. Each location has a stable URL that reopens the same view.
- A project that was created but never drafted, or only partly drafted, reopens without loss.
- A directory that is missing, unreadable, not a Trellis project, or already open in another running studio is reported to the operator in words, with what they can do next. It is never shown as an empty project.
- Creating a project in a directory that already holds files does not overwrite them. The operator is told and chooses a different directory or stops.

## Acceptance criteria

1. From a clean machine state, the operator starts the studio, creates a project, and sees Main empty and an empty Integration thread.
2. After closing the browser and after restarting the studio, the project and the last viewed location reopen from the studio's root address and from the stored location's own URL.
3. Opening a deleted, moved, unreadable, non-project or already-open directory shows a distinct message for each case. A lock left by a crashed studio does not block reopening. None of them presents an empty project or changes the directory.
4. Creating a project in a non-empty directory leaves every existing file unchanged.
5. The studio is reachable only from the local machine.
6. The created project's Git repository is valid and independent of Trellis's own repository.
7. The collapsed and expanded states of the sidebar and conversation panel match the boards at a 1440 × 900 viewport. Status text is legible in words as well as color.

## Scope boundaries

- Excludes references, conversation replies, the Studio Agent, run configs, execution, results and Main acceptance.
- Includes whatever backend and frontend foundations the behavior above needs, such as the loopback API, generated API types and the project store.
- Excludes any engine integration. This feature needs nothing from `optimus`, `comfy-opt` or ComfyUI.

## Delivered status

The marker requirement above applies to writable Studio state, meaning projects the studio creates and later writes drafts, conversations and Main to. Browsing an existing Optimus repository needs no marker. Such a repository opens read-only, and the studio writes nothing to it. The acceptance criteria above are kept as written for the original feature.

## Open questions

None. A folder-browsing picker can be added by a later feature if typing a path proves inadequate.
