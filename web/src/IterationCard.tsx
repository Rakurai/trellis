import type { ReactNode } from "react";
import { Box, Typography } from "@mui/material";
import { mono } from "./browseStyles";
import { Disclosure } from "./Disclosure";
import type { IterationChange, IterationRecord, IterationSetting, Observation } from "./iteration";

const label = { fontSize: 12, fontWeight: 600, letterSpacing: ".06em", textTransform: "uppercase", color: "text.secondary", mb: 0.5 } as const;
const text = { fontSize: 13, overflowWrap: "anywhere" } as const;
const list = { m: 0, p: 0, listStyle: "none" } as const;
const exact = { ...mono, color: "text.secondary", overflowWrap: "anywhere" } as const;

/** One labelled part of the card; the label names the region for assistive technology as well as showing it. */
function Part({ name, children }: { name: string; children: ReactNode }) {
  return (
    <Box component="section" aria-label={name} sx={{ mb: 2 }}>
      <Typography component="h3" sx={label}>
        {name}
      </Typography>
      {children}
    </Box>
  );
}

function Changes({ name, changes, none }: { name: string; changes: IterationChange[]; none: string }) {
  return (
    <Box sx={{ mb: 1.5 }}>
      <Typography component="h4" sx={label}>
        {name}
      </Typography>
      {changes.length === 0 ? (
        <Typography sx={text}>{none}</Typography>
      ) : (
        <Box component="ul" aria-label={name} sx={list}>
          {changes.map((change, position) => (
            <Typography component="li" key={position} sx={text}>
              {change.label}
            </Typography>
          ))}
        </Box>
      )}
    </Box>
  );
}

/** What a setting asked for and what took effect; one value when they agree. */
function settingWords({ requested, effective }: IterationSetting): string {
  return requested === effective ? effective : `Requested ${requested}, effective ${effective}`;
}

/** What one observation says, in the words the result page uses elsewhere: a zero is a score, unjudged and a failed assessment are neither. */
function observationWords({ name, outcome }: Observation): string {
  switch (outcome.kind) {
    case "scored":
      return `${name}: ${outcome.value}`;
    case "unjudged":
      return `${name}: Unjudged. The evaluator kept the image but scored nothing.`;
    case "failed":
      return `${name}: Evaluation failed. ${outcome.reason}`;
  }
}

function Output({ record, imageName, identity }: { record: IterationRecord; imageName: string; identity: boolean }) {
  const { output } = record;
  return (
    <Box component="section" aria-label="Output" sx={{ mb: 2 }}>
      {output.state === "retained" && (
        <Box
          component="img"
          src={output.url}
          alt={imageName}
          sx={{ width: "100%", maxWidth: 360, borderRadius: 1, display: "block", bgcolor: "background.paper" }}
        />
      )}
      {output.state === "unavailable" && (
        <Typography sx={{ ...text, p: 2, border: "1px dashed", borderColor: "text.secondary", borderRadius: 1 }}>Image unavailable</Typography>
      )}
      {output.state === "none" && (
        <Typography sx={{ ...text, p: 2, border: "1px dashed", borderColor: "text.secondary", borderRadius: 1 }}>
          No output was retained
        </Typography>
      )}
      {output.state !== "none" && identity && <Typography sx={{ ...exact, mt: 0.5 }}>{output.identity}</Typography>}
    </Box>
  );
}

/**
 * One iteration, read from a typed record: the output, how it ended and what changed first, then the request and the exact
 * identities beneath. It is read-only: it never offers to render, publish or approve, and it measures only through `measure`,
 * which a composition supplies and which appears with the assessment. An absent assessment is plainly unmeasured, never a failure;
 * once measured it lists each observation and makes no such claim.
 */
export function IterationCard({
  record,
  identitiesCollapsed = false,
  imageName,
  measure,
}: {
  record: IterationRecord;
  identitiesCollapsed?: boolean;
  imageName?: string;
  measure?: ReactNode;
}) {
  const { execution, parent } = record;
  // A collapsed card keeps the exact identities behind one disclosure; the ordinary card shows them where they belong.
  const exactly = !identitiesCollapsed;
  const identities = (
    <>
      {record.output.state !== "none" && <Typography sx={exact}>{record.output.identity}</Typography>}
      {parent.kind !== "empty_origin" && (
        <Part name="Starting from">
          <Typography sx={exact}>{parent.id}</Typography>
          <Typography sx={exact}>{`Workflow version ${parent.workflow_version}`}</Typography>
        </Part>
      )}
      {record.inputs.map((input, position) => (
        <Typography key={position} sx={exact}>{`${input.role} ${input.identity}`}</Typography>
      ))}
      <Part name="Identity">
        <Typography sx={exact}>{record.id}</Typography>
      </Part>
    </>
  );
  return (
    <Box component="section" aria-label="Iteration" sx={{ mt: 2, mb: 2, maxWidth: 760 }}>
      <Typography component="h2" sx={{ fontSize: 16, fontWeight: 600, mb: 1 }}>
        {record.title}
      </Typography>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 3 }}>
        <Box sx={{ flex: "1 1 280px" }}>
          <Output record={record} imageName={imageName ?? `Output of ${record.id}`} identity={exactly} />
        </Box>
        <Box sx={{ flex: "1 1 280px" }}>
          <Part name="Execution">
            <Typography sx={{ ...text, fontWeight: 600 }}>{execution.status === "succeeded" ? "Succeeded" : "Failed"}</Typography>
            {execution.status === "failed" && <Typography sx={text}>{execution.summary}</Typography>}
          </Part>
          <Part name="Assessment">
            {record.assessment.kind === "absent" ? (
              <Typography sx={text}>Not measured</Typography>
            ) : (
              <Box component="ul" aria-label="Observations" sx={list}>
                {record.assessment.observations.map((observation, position) => (
                  <Typography component="li" key={position} sx={{ ...text, mb: 0.5 }}>
                    {observationWords(observation)}
                  </Typography>
                ))}
              </Box>
            )}
            {measure}
          </Part>
          <Box component="section" aria-label="Changes" sx={{ mb: 2 }}>
            <Changes name="Requested" changes={record.changes.requested} none="Nothing was requested." />
            <Changes name="Applied" changes={record.changes.applied} none="Nothing was applied." />
          </Box>
        </Box>
      </Box>
      <Part name="Request">
        <Typography sx={text}>{record.request.text}</Typography>
      </Part>
      {(exactly || parent.kind === "empty_origin") && (
        <Part name="Starting from">
          {parent.kind === "empty_origin" ? (
            <Typography sx={text}>Empty origin</Typography>
          ) : (
            <>
              <Typography sx={exact}>{parent.id}</Typography>
              <Typography sx={exact}>{`Workflow version ${parent.workflow_version}`}</Typography>
            </>
          )}
        </Part>
      )}
      <Part name="Inputs">
        <Box component="ul" aria-label="Inputs" sx={list}>
          {record.inputs.map((input, position) => (
            <Box component="li" key={position} aria-label={input.role} sx={{ mb: 0.5 }}>
              <Typography component="span" sx={{ ...text, fontWeight: 600, mr: 1 }}>
                {input.role}
              </Typography>
              <Typography component="span" sx={{ ...text, mr: 1 }}>
                {input.filename}
              </Typography>
              {exactly && (
                <Typography component="span" sx={exact}>
                  {input.identity}
                </Typography>
              )}
            </Box>
          ))}
        </Box>
      </Part>
      <Part name="Settings">
        <Box component="ul" aria-label="Settings" sx={list}>
          {record.settings.map((setting) => (
            <Box component="li" key={setting.name} aria-label={setting.name} sx={{ mb: 0.5 }}>
              <Typography component="span" sx={{ ...text, fontWeight: 600, mr: 1 }}>
                {setting.name}
              </Typography>
              <Typography component="span" sx={text}>
                {settingWords(setting)}
              </Typography>
            </Box>
          ))}
        </Box>
      </Part>
      {exactly ? (
        <Part name="Identity">
          <Typography sx={exact}>{record.id}</Typography>
        </Part>
      ) : (
        <Disclosure label="Exact identities">{identities}</Disclosure>
      )}
    </Box>
  );
}
