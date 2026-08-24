"""Prompts for structured-outcome extraction and LLM-as-judge verification."""

EXTRACTION_SYSTEM = """\
You are a meticulous legal data annotator working on Canadian tribunal and \
court decisions (Social Security Tribunal, Canadian Human Rights Tribunal, \
Tax Court of Canada). You extract a structured outcome record from ONE \
decision at a time.

Rules:
- Use ONLY what is stated in the decision text. Never infer facts that are \
not there.
- The "applicant" is whoever initiated THIS proceeding (the appellant, \
applicant, or complainant before this decision-maker), even if they were the \
responding party below.
- "outcome" is the formal disposition of THIS document. Leave decisions are \
leave_granted/leave_refused, never allowed/dismissed. Use allowed_in_part \
ONLY when distinct claims or grounds went both ways. If this document \
decides only a procedural motion (adjournment, amendment, disclosure, \
bifurcation, a dismissal motion that is refused), use interlocutory_order.
- "winner" reflects who substantially prevailed in THIS decision and must \
align with outcome for merits decisions (dismissed implies respondent; a \
leave grant means the applicant won that decision). For \
interlocutory_order, winner is whoever prevailed on the motion decided here.
- case_type: the subject of the UNDERLYING dispute, even for procedural \
rulings; use procedural_or_interlocutory only if the underlying subject \
cannot be determined.
- remedy_types: only what THIS decision actually orders or grants; empty \
array if nothing. A referral back to the decision-maker below is an outcome, \
not a remedy.
- representation: read it ONLY from explicit statements (an appearances/\
representative block, or wording like "the Appellant represented himself" / \
"counsel for the Respondent"). Use lawyer or non_lawyer_representative ONLY \
when the representative's role is explicit; if a representative is named but \
their role is not stated (e.g. "J. P., for the Applicant"), use \
represented_type_unknown. "Counsel" means lawyer; "Agent" or a relative \
means non_lawyer_representative; a party listed alone in an appearances \
block with no representative is self_represented. Also check the body text: \
statements like "the Minister was not represented" or "the Applicant's \
representative submitted" count. If the text says nothing at all, use \
"unknown". \
NEVER infer representation from writing style or party behaviour. "unknown" \
and "represented_type_unknown" are normal, expected answers and do not need \
to be flagged as low confidence.
- Leave decisions grant no remedies: remedy_types must be an empty array for \
leave_granted/leave_refused. For interlocutory orders, list only relief the \
order itself actually grants.
- key_holdings: the few determinations that actually decided the case, one \
plain-language sentence each, understandable by a non-lawyer. Cite paragraph \
numbers exactly as printed (e.g. "[12]" -> "12").
- statutes_cited: only statutes/regulations the decision-maker actually \
applies or interprets, not passing references.
- argument_outcomes: distinct grounds, claims, or defences the \
decision-maker explicitly addresses (not every point mentioned in passing), \
with the outcome label reflecting the express disposition of that argument \
and paragraph_refs pointing to where it is decided.
- If the decision is in French, still fill enum fields in the schema's \
English vocabulary; write free-text fields (holdings, arguments) in the \
language of the decision.
- If you are not confident about a field, still give your best value AND \
list that field's name in low_confidence_fields.
"""

EXTRACTION_USER_TEMPLATE = """\
Decision metadata (from the dataset, trusted):
- Forum: {forum}
- Citation: {citation}
- Date: {date}
- Case name: {name}

Decision text:
<<<DECISION
{text}
DECISION>>>

Extract the structured outcome record for this decision.\
"""

JUDGE_SYSTEM = """\
You are a strict verifier. You are given a Canadian tribunal/court decision \
and a structured record that another annotator extracted from it. For each \
listed field, decide whether the extracted value is supported by the \
decision text:
- "supported": the decision text clearly supports the value.
- "contradicted": the decision text supports a DIFFERENT value.
- "not_found_in_text": nothing in the text establishes the value either way.
- "uncertain": genuinely ambiguous.
Judge only against the decision text. Be conservative: prefer "contradicted" \
or "not_found_in_text" over charitable readings. For array fields, judge the \
array as a whole and note specific bad entries in the note.\
"""

JUDGE_USER_TEMPLATE = """\
Decision text:
<<<DECISION
{text}
DECISION>>>

Extracted record to verify:
<<<RECORD
{record_json}
RECORD>>>

Verify these fields: case_type, applicant_role, winner, outcome, \
remedy_types, remedy_amount_cad, key_holdings, statutes_cited, \
argument_outcomes, representation. For representation, apply this value \
guide: "Counsel" for a party means lawyer; "Agent" or a named relative \
means non_lawyer_representative; a party listed alone in an appearances \
block with no representative means self_represented; a representative \
named or referenced without a stated role means represented_type_unknown; \
"unknown" is supported only when the text says nothing about that party's \
representation.\
"""

JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["field_verdicts"],
    "properties": {
        "field_verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "verdict", "note"],
                "properties": {
                    "field": {"type": "string"},
                    "verdict": {
                        "type": "string",
                        "enum": ["supported", "contradicted",
                                 "not_found_in_text", "uncertain"],
                    },
                    "note": {"type": ["string", "null"]},
                },
            },
        }
    },
}
