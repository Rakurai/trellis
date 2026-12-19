import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { branchesKey, ensureOk, short, unwrap } from "./queries";
import { useUnsentStore } from "./unsent";

export type BranchKind = "branch" | "explore" | "integrate";

/** The name offered for a new branch; the operator may edit it. */
export const proposedName = (kind: BranchKind, sha: string) => `${kind}-${short(sha)}`;

export const exploreText = (sha: string) => `Explore from card ${short(sha)}. I want to try: `;

/** Making a branch from a card and opening it, and the two things that follow it: a starting text, or the integrate message. */
export function useBranching() {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();
  const unsent = useUnsentStore();

  /** Opening comes after the list is read again, or the workspace would find the branch missing and go to Main. */
  const open = async (name: string) => {
    await queries.invalidateQueries({ queryKey: branchesKey });
    navigate(`/branch/${name}`);
  };
  const create = async (body: { name: string; from: string; parent?: string; integrates?: string }) =>
    unwrap(await api.POST("/api/project/branches", { body }), "The studio did not make the branch.");

  /** The composer of a branch gets the starting text after anything already typed there. */
  const fillComposer = (branch: string, sha: string) => {
    const typed = unsent.read(branch);
    unsent.write(branch, typed ? `${typed}\n${exploreText(sha)}` : exploreText(sha));
  };

  return {
    fillComposer,
    async branch(name: string, from: string, parent: string) {
      await create({ name, from, parent });
      await open(name);
    },
    async explore(name: string, from: string, parent: string) {
      await create({ name, from, parent });
      fillComposer(name, from);
      await open(name);
    },
    /** `again` first deletes the branch of that name, the way Start again repeats an integration from Main's new tip. */
    async integrate(name: string, card: string, again = false) {
      if (again) ensureOk(await api.DELETE("/api/project/branches/{branch}", { params: { path: { branch: name } } }), "The studio did not delete the branch.");
      await create({ name, from: card, integrates: card });
      unwrap(
        await api.POST("/api/project/branches/{branch}/thread/messages", {
          params: { path: { branch: name } },
          body: { text: `Integrate card ${short(card)} into Main`, attachments: [] },
        }),
        "The studio did not accept the message.",
      );
      await open(name);
    },
  };
}
