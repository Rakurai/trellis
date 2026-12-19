# Project intent

Trellis is a local GUI over a project's Git repository, for one operator who builds ComfyUI image workflows with Optimus and comfy-opt and wants to see and steer that work without the command line. It runs on the operator's machine, opens one project at a time and has no accounts, sharing or hosting.

## Model

- A **commit is a card**: one workflow change or one try of an experiment, with its rendered images, scores and the reason it stopped. Optimus writes the commit; Trellis only reads it. The project's setup commit and commits made by hand are not cards.
- A **branch is a conversation**: the operator talks with the Studio Agent on a branch, and the agent prepares that branch's next card. Main is the project's established workflow. A branch made from a card shares its parent's conversation up to that card.
- **Every change goes through the one Optimus operation** (`clo optimize`). Trellis never edits a workflow, renders, scores or commits itself, and the Studio Agent cannot submit. The operator presses Submit.
- **Experiments never run on Main.** An experiment explores toward a goal and tries several changes on its own; it runs on a branch made from a card, and every try lands as a card, including abandoned ones with their reason.
- An **integration** brings one card into Main. It is an experiment on a branch from Main's tip that carries the source card's workflow difference and a combined goal. **Approve** squashes the branch into Main, and only then does Main change.

## What the operator does

1. Creates a project or opens one, then describes what the workflow should do, attaching pictures and optionally a ComfyUI export.
2. Reviews the open card, which says in words what will be changed and what the images are judged on, and presses Submit.
3. Reads the resulting cards: images, scores, failed tries, the diff and the goal behind each.
4. Makes a change on Main, branches from any card to explore, or integrates a card into Main, and deletes branches that led nowhere.

## What Trellis does not do

- No second history: state about a branch's conversation, open card and uploads lives under the repository's Git directory and never in the work tree. Everything else comes from Git and Optimus.
- No scoring, ranking or judgment of its own. It shows what Optimus and comfy-opt recorded.
- No choice of limits. The first change writes the project's policy file with defaults; later limits are edited by hand in Git.
- No concurrent runs: one run is active in a project at a time.
- No remote Git, pull requests, sharing, multi-user use or hosted deployment. The server accepts only loopback requests.
- No video, no non-ComfyUI platforms and no editing of a workflow's nodes by hand.

The mockups in `docs/design/mockups/` are the visual reference for the three-column workspace: branches, cards, conversation. This document governs where a board differs.
