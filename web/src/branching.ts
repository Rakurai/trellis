import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useApi } from "./api/ApiContext";
import { branchesKey, ensureOk, short, unwrap } from "./queries";

/** Making an integration branch from a commit and opening it, with its integrate message. */
export function useBranching() {
  const api = useApi();
  const queries = useQueryClient();
  const navigate = useNavigate();

  /** Opening comes after the list is read again, or the workspace would find the branch missing and go to Main. */
  const open = async (name: string) => {
    await queries.invalidateQueries({ queryKey: branchesKey });
    navigate(`/branch/${name}`);
  };
  const create = async (body: { name: string; from: string; parent?: string; integrates?: string }) =>
    unwrap(await api.POST("/api/project/branches", { body }), "The studio did not make the branch.");

  return {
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
