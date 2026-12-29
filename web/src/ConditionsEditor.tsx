import { Box, Button, MenuItem, TextField, Typography } from "@mui/material";
import { quiet } from "./theme";

type Row = Record<string, unknown>;
type FieldError = { field: string; message: string };

type Props = {
  conditions: Row[];
  summaries: Row[];
  disabled: boolean;
  errors: FieldError[];
  onChange: (conditions: Row[]) => void;
};

const COMPARATORS: [string, string][] = [
  ["lt", "is less than"],
  ["le", "is at most"],
  ["gt", "is greater than"],
  ["ge", "is at least"],
  ["eq", "equals"],
  ["ne", "does not equal"],
];

/** How a mechanical condition reads a try's summary x against the starting summary s, as Optimus defines it. */
const RELATIVES: [string, string, string][] = [
  ["", "Absolute value", "Compares the try's summary value x itself with the threshold."],
  ["difference", "Difference from start", "Compares x − s, the try's value minus the starting value, with the threshold."],
  ["fractional_reduction", "Fractional reduction", "Compares (s − x) / s with the threshold, where 0.25 means a quarter lower than the start. Undefined when s is zero."],
  ["fractional_increase", "Fractional increase", "Compares (x − s) / s with the threshold, where 0.25 means a quarter higher than the start. Undefined when s is zero."],
];

const str = (value: unknown): string => (typeof value === "string" ? value : "");
const num = (value: unknown): string => (typeof value === "number" ? String(value) : "");

const blankMechanical = (summaries: Row[]): Row => ({ type: "mechanical", summary_id: str(summaries[0]?.summary_id), comparator: "ge", threshold: 0 });

/** The target conditions of an exploration as rows to edit; every change reports the whole list. Whether a condition is met is Optimus's to judge. */
export function ConditionsEditor({ conditions, summaries, disabled, errors, onChange }: Props) {
  const messages = (prefix: string) => errors.filter((each) => each.field === prefix || each.field.startsWith(`${prefix}.`)).map((each) => each.message);
  const problem = (prefix: string) => {
    const found = messages(prefix);
    return { error: found.length > 0, helperText: found.length > 0 ? found.join(" ") : undefined };
  };
  const elsewhere = errors.filter((each) => !/^conditions\.\d+/.test(each.field) && /^conditions(\.|$)/.test(each.field));

  const set = (index: number, next: Row) => onChange(conditions.map((condition, at) => (at === index ? next : condition)));
  const patch = (index: number, change: Row) => set(index, { ...conditions[index], ...change });
  const setRelative = (index: number, relative: string) => {
    const rest = { ...conditions[index] };
    delete rest.relative;
    set(index, relative === "" ? rest : { ...rest, relative });
  };
  const setType = (index: number, type: string) => set(index, type === "interpretive" ? { type, text: "" } : blankMechanical(summaries));
  const setReference = (index: number, reference: string) => {
    const rest = { ...conditions[index] };
    delete rest.reference;
    set(index, reference.trim() === "" ? rest : { ...rest, reference });
  };

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1.5 }}>
      <Typography variant="subtitle2">Target conditions</Typography>
      <Typography sx={quiet}>Every condition must hold for the target to be attained. With none, no target is assessed.</Typography>
      {conditions.map((condition, index) => {
        const prefix = `conditions.${index}`;
        const interpretive = condition.type === "interpretive";
        const relative = str(condition.relative);
        const meaning = RELATIVES.find(([value]) => value === relative)?.[2];
        return (
          <Box key={index} component="section" aria-label={`Condition ${index + 1}`} sx={{ display: "flex", flexDirection: "column", gap: 1, p: 1.5, border: 1, borderColor: "divider", borderRadius: 1 }}>
            <Box sx={{ display: "flex", gap: 1, alignItems: "flex-start", flexWrap: "wrap" }}>
              <TextField select label="Kind" size="small" value={interpretive ? "interpretive" : "mechanical"} disabled={disabled} onChange={(event) => setType(index, event.target.value)} sx={{ width: 160 }}>
                <MenuItem value="mechanical">Mechanical</MenuItem>
                <MenuItem value="interpretive">Interpretive</MenuItem>
              </TextField>
              {interpretive ? (
                <>
                  <TextField
                    label="Target"
                    size="small"
                    multiline
                    value={str(condition.text)}
                    disabled={disabled}
                    {...problem(`${prefix}.text`)}
                    onChange={(event) => patch(index, { text: event.target.value })}
                    sx={{ flex: 1, minWidth: 260 }}
                  />
                  <TextField
                    label="Reference iteration (optional)"
                    size="small"
                    value={str(condition.reference)}
                    disabled={disabled}
                    {...problem(`${prefix}.reference`)}
                    onChange={(event) => setReference(index, event.target.value)}
                    sx={{ width: 220 }}
                  />
                </>
              ) : (
                <>
                  <TextField
                    select
                    label="Summary"
                    size="small"
                    value={summaries.some((summary) => summary.summary_id === condition.summary_id) ? str(condition.summary_id) : ""}
                    disabled={disabled}
                    {...problem(`${prefix}.summary_id`)}
                    onChange={(event) => patch(index, { summary_id: event.target.value })}
                    sx={{ width: 160 }}
                  >
                    {summaries.map((summary) => (
                      <MenuItem key={str(summary.summary_id)} value={str(summary.summary_id)}>
                        {str(summary.summary_id)}
                      </MenuItem>
                    ))}
                  </TextField>
                  <TextField select label="Measured as" size="small" value={relative} disabled={disabled} {...problem(`${prefix}.relative`)} onChange={(event) => setRelative(index, event.target.value)} sx={{ width: 220 }}>
                    {RELATIVES.map(([value, label]) => (
                      <MenuItem key={value} value={value}>
                        {label}
                      </MenuItem>
                    ))}
                  </TextField>
                  <TextField select label="Comparator" size="small" value={str(condition.comparator) || "ge"} disabled={disabled} {...problem(`${prefix}.comparator`)} onChange={(event) => patch(index, { comparator: event.target.value })} sx={{ width: 170 }}>
                    {COMPARATORS.map(([value, label]) => (
                      <MenuItem key={value} value={value}>
                        {label}
                      </MenuItem>
                    ))}
                  </TextField>
                  <TextField
                    label="Threshold"
                    type="number"
                    size="small"
                    value={num(condition.threshold)}
                    disabled={disabled}
                    {...problem(`${prefix}.threshold`)}
                    onChange={(event) => patch(index, { threshold: event.target.value.trim() === "" || Number.isNaN(Number(event.target.value)) ? 0 : Number(event.target.value) })}
                    slotProps={{ htmlInput: { step: "any" } }}
                    sx={{ width: 140 }}
                  />
                </>
              )}
              <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => onChange(conditions.filter((_, at) => at !== index))}>
                {`Remove condition ${index + 1}`}
              </Button>
            </Box>
            {interpretive ? (
              <Typography sx={quiet}>Optimus judges this in words. A reference iteration can illustrate the intended result.</Typography>
            ) : (
              meaning && <Typography sx={quiet}>{meaning}</Typography>
            )}
          </Box>
        );
      })}
      {elsewhere.map((each) => (
        <Typography key={`${each.field}${each.message}`} color="error" variant="caption">
          {each.message}
        </Typography>
      ))}
      <Box sx={{ display: "flex", gap: 1 }}>
        <Button variant="outlined" color="inherit" disabled={disabled || summaries.length === 0} onClick={() => onChange([...conditions, blankMechanical(summaries)])}>
          Add mechanical condition
        </Button>
        <Button variant="outlined" color="inherit" disabled={disabled} onClick={() => onChange([...conditions, { type: "interpretive", text: "" }])}>
          Add interpretive condition
        </Button>
      </Box>
    </Box>
  );
}
