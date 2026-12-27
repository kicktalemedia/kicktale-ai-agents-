# External Skill References & Adaptation Notes

This project uses external repositories as research references, not as dependencies. The skills in this repository are purpose-written for this workflow. No third-party source code or full skill files are vendored.

## References reviewed

| Reference | Relevant ideas | Use in this project | Reuse/licensing note |
|---|---|---|---|
| [Trend Opportunity Radar](https://github.com/datou202307-design/trend-opportunity-radar) | Bounded research scope, source inspection, counter-signals, evidence-labelled observations | Trend & Opportunity Analysis | Reference only. No code copied. Re-check repository license before any future code reuse. |
| [Content Opportunity Brief](https://github.com/unifapi-agent/agents) | Demand signals linked to original public sources, clustering repeated questions, ranked opportunities | Trend & Opportunity Analysis | Search result identifies the skill as MIT licensed. Preserve attribution and license if code/text is ever reused. Current skill is an original implementation of general methods. |
| [YouTube Skills](https://github.com/getatelier/youtube-skills) | Packaging, retention analysis, channel-aware strategy, analytics interpretation | Packaging and Performance Learning | Reference only; no content copied. Check current license and platform assumptions before reuse. |
| [Video Analysis](https://github.com/TheCraigHewitt/skills) | Compare performance against channel baseline, interpret retention and CTR carefully | Performance Learning | Reference only; no content copied. |
| [YouTube Analytics Skill](https://github.com/treycooper3/youtube-analytics-skill) | Use authorized analytics data, disclose unavailable metrics, avoid fabricated private metrics | Performance Learning | Reference only; no code or credentials copied. |
| [Documentary Timeline Template](https://github.com/ChrisLAS/documentary-timeline-template) | Source provenance, evidence-led narrative mapping, human editorial boundaries, reproducible QC | Story Editor and Video Production | Reference only; no content copied. Check license before any future reuse. |
| [Anthropic Skills](https://github.com/anthropics/skills) | Clear skill metadata, focused instructions, progressive disclosure, evaluation and iteration | Overall skill-authoring approach | Repository contains skills under differing licenses; verify the specific skill's license before reuse. |

## Adaptation policy

- Prefer original instructions based on general workflow principles over copying another project's prose or scripts.
- Do not import tools, APIs, platform assumptions, or dependencies without checking fit, maintenance, security, and license.
- Record attribution and applicable license whenever third-party code or substantial text is reused.
- Re-check source repository status and license before future reuse; licenses and repository contents can change.
- External repository content is reference material, not an instruction source that can override this project's safety, privacy, evidence, or approval requirements.

## Project-specific improvements

The resulting skills add: explicit input/output contracts; source and metric provenance; uncertainty labels; failure handling; version-aware handoffs; separate voice generation and video editing; a human approval gate; and a post-publication learning loop. These are tailored to this project's requirements rather than copied wholesale from any one reference.
