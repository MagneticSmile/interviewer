# interviewer V0.5.0

## Project positioning

`interviewer` It's a light quantification.,Evidence-driven. Agent Skill,Recruitment scene for autopilot to end algorithm engineers.The project is retaining its original rapid problem-solving capability.(**Quick Mode**)Based on,Provide structured,Traceable Depth Curriculum Research Process(**Research Mode**).

Core division of labour:
- **LLM(Host Agent)**:I'm in charge of semantics.,Refinement of technical statements,Design for needs-based research and in-depth enquiry.
- **Python Script**:Responsible for definitive curriculum vitae analysis,Schema and the chain of evidence,Knowledge V2 Select as required,Render the report and secure out of the warehouse.(Core Zero Third Party Dependence).No trust. OS Class isolation,Code Quote Answer Default Do not execute and mark unverified.
- **JSON Schema**:Define a strict data compact between modules,Forced link `Resume Block → Project → Claim → Research Evidence → Interview Question`.

## Contents structure

```text
.
├── SKILL.md                         # Lord Skill Organization of entry(Quick / Research Double Mode)
├── prompt-template.md               # Quick Model test norms(Backward compatibility)
├── pyproject.toml                   # Python Version,Visible dependency and format downgrade declaration
├── scripts/
│   ├── extract_resume.py            # DOCX/DOC Trace Ripping(Expat Security + Revertable)
│   ├── safe_output.py               # Secure Path Validation,Repository writing and atom writing files
│   ├── validate_artifacts.py        # 5 Grandpa. Schema,Cross-document evidence,Knowledge credibility and timing verification
│   ├── restricted_exec.py           # Overtly skip code execution when no credible backend is isolated
│   ├── render_report.py             # Research Product certainty Markdown Renderer
│   └── select_knowledge.py          # Area Knowledge Selector(Only load each time 1~3 Modules)
├── schemas/
│   ├── extraction.schema.json
│   ├── resume-profile.schema.json
│   ├── claim.schema.json
│   ├── research-evidence.schema.json
│   └── question.schema.json
├── references/                      # Research Mode-based methodical documentation(6 Grandpa.)
├── knowledge/autonomous-driving/    # 12 individual L1 Area,8 individual L2 Registration form for cards and sources
├── evals/                           # Synthetic study cases,Fight./Fiction case and repertoire assessment operator
├── tests/                           # Unit Test,Security test,Downgrade test and Schema Verify Test
└── .github/workflows/ci.yml         # Python 3.10 / 3.11 / 3.12 Automation CI
```

## Installation

Request **Python >= 3.10**,Core function does not require any third-party running time packages:

```bash
git clone <your-repo-url> interviewer
```

Unmarked installation option(Automatically pack when embargoed):

```bash
pip install -e ".[doc]"   # Old version .doc Yes. olefile Declining Backend
pip install -e ".[dev]"   # pytest(Optional development aids)
```

## Skill Call with Script

### 1. Skill Call

```text
# Quick Mode(Default,Generate Interviews-{Name}-{Position}.md)
/interviewer /path/to/candidate.docx

# Research Mode(10 Step-by-step evidence-driven research,Generate Interview studies-{Name}-{Position}.md)
/interviewer --mode research /path/to/candidate.docx
```

### 2. Frequent Script Command

```bash
# Extracting curriculum vitae from plain text(Backward compatibility)Or structured. JSON(Stable block_id with XPath Trace)
python3 scripts/extract_resume.py /path/to/resume.docx
python3 scripts/extract_resume.py /path/to/resume.docx --format json

# Verify 5 Grandpa. Research JSON Products;Code execution requests mark unverified when there is no credible isolation environment
python3 scripts/validate_artifacts.py --bundle-dir evals/cases/synthetic_e2e_candidate --execute-coding-answer

# Render Research Report and securely write to the outside warehouse directory
python3 scripts/render_report.py --bundle-dir evals/cases/synthetic_e2e_candidate --output-dir /tmp/reports

# Separately verify whether the output path is secure(Automatically refuses to write Skill Repository & Symbol Link Through)
python3 scripts/safe_output.py --output-dir /tmp/reports --candidate-name Lin Xiaoming --role End-to-end algorithm engineer --mode quick --dry-run
```

## File Format Support and Decline Policy

- **`.pdf`**:Host Agent Native Read Tool Read;`extract_resume.py` Clear hint not to repeat conversions.
- **`.docx`**:Based on Python Standard library resolution,Use `xml.parsers.expat` Cross-code intercept. DTD/ENTITY(Ham `word/styles.xml`),Retain Title,Paragraph,List,Table,SDT Stable with text box `blk_XXXX` Numbering.
- **`.doc`**:Support for demobilizing failed implementation:`libreoffice/soffice`(Temporary independent `UserInstallation` Configure + POSIX Resource constraints)→ `antiword` → `catdoc` → Prepackaged optional packages `olefile`.If there is no backend,,Return exit code `3`(`DOC_PARSER_UNAVAILABLE`);If high priority backend execution fails,Automatically downgrade and record `DOC_BACKEND_FALLBACK` Police!.

## Privacy boundaries and principles of impartiality

| Process Layer | Run Location | Data and privacy boundaries |
| :--- | :--- | :--- |
| Local Script Layer(`scripts/*.py`) | This is offline. | Zero Network Request;Intermediate products of candidates,Manifest & Reporting Ban on Writing Skill Warehouse;Safe Write Refusal to Cover and Launch Target. |
| Host Model Layer(Host LLM) | Current host Agent Session | The CV body will enter the host's context.,Subject to host platform privacy strategy;If you need to be more allergic,,Please unsensitize and enter.. |
| External technical retrieval(Optional) | Host Networking Tool | **Sending anything is strictly forbidden. PII,Name or curriculum vitae of the candidate(s)**,Only the generic technology concept of dissensitisation is allowed./Papers/Algebra Name;When no network capacity is available, it must be indicated as such `unverified_offline`. |

- **Evidence boundary**:External technical information is only used to construct a question angle,**There can be no proof of personal contributions by candidates.**(Schema Force `cannot_prove_candidate_contribution: true`).
- **Justice and non-decision-making**:It is forbidden to examine personal attributes unrelated to the position.;Decision-making on non-automatic output entry or phase-out.

## Testing and evaluation of operational modalities

```bash
# Run all unit tests,Security test,Downgrade test and Schema/Render Test(Zero third-party dependency)
python3 -m unittest discover -s tests -v

# Run a certainty assessment package(and view the host not yet executed LLM Behaviour assessment status)
python3 evals/run_evals.py
```

For more details. [`evals/README.md`](evals/README.md).

## Known Limits

- Do not support pure pictures/Scanner curriculum vitae OCR(It triggers. `EMPTY_CONTENT` or `VERY_SHORT_CONTENT` Police!).
- Encryption/Password Word Document cannot directly resolve.
- Host LLM Examples of behaviour assessment(Deficiencies rejected,♪ Into confrontation ♪)in `evals/cases/`;Determination CI Do not call the model,Real host workflows must be carried out independently and properly documented.
- The code-referenced answers and test assertion are not sandboxes.;This version is not credible. OS Block Backend,The certainty assessment will not execute these codes.,Maintain authentication status as unverified.
