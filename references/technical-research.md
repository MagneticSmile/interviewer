# Guidelines for research on technical information as required(Research Steps 7 · Knowledge V2)

This guide is only available Research Load as needed in the implementation of technical background studies in mode.The output must match `schemas/research-evidence.schema.json`(`schema_version: "0.5.0"`).

## 1. Red Line for Core Reliability

1. **Strict distinction `local_reference` with `source_verified`**:
   - Read this repository `knowledge/autonomous-driving/` Down L1 Field document or L2 Model/Base Card,Outputs only `evidence_origin: "local_reference"` and `verification_status: "local_reference_only"`.
   - **It's forbidden.**Because I read local. `.md` The document labels the technical fact as `source_verified`.
   - Only quotes. `knowledge/autonomous-driving/sources/registry.json` of which `verified_date` and URL A precise match of first-hand sources(or the provenance of the actual online search and validation of the current session)Time,Other Organiser `evidence_origin: "source_verified"`.
2. **External technical information must not prove the personal contribution of the candidate**:All `evidence_items` It must be fixed. `cannot_prove_candidate_contribution: true`.
3. **It's forbidden to invent any source.**:No memory. URL,arXiv Numbering,Thesis year or reference score.
4. **Network Query Zero PII**:If the host has access to the Internet,Retrieval words only allowed `claim.research_query_topics` in abstract technical terms,The names of candidates are strictly forbidden.,School,Intra-company code or curriculum vitae.

## 2. Compulsively load processes on a needs-based basis(Prohibit Full Reading)

1. Completed `claims.json` with `resume-profile.json` Back,**Yes.**Call certainty selector:
   ```bash
   python3 "<skill_dir>/scripts/select_knowledge.py" \
     --claims-file "<tmp_bundle_dir>/claims.json" \
     --profile-file "<tmp_bundle_dir>/resume-profile.json" \
     --output-manifest "<tmp_bundle_dir>/knowledge-manifest.json"
   ```
   - Selector will be based on hit frequency.,Statement of importance,Pending verification of gap relevance to target position,In Default Budget(`max_l1=3, max_l2=3, max_total=5, max_chars=18000`,Yes. CLI Parameter Overwrite)Inside return should load L1 with L2 List of documents.
2. **Read Only**Selector returned `selected_l1` with `selected_l2` Documentation,and will load a summary into `research-evidence.json` Yes. `knowledge_loading_record` Fields.

## 3. Accurate specification of the status of four source categories

| scene | `evidence_origin` | `verification_status` | `sources` Request |
| :--- | :--- | :--- | :--- |
| Local only L1/L2 Knowledge base | `local_reference` | `local_reference_only` | Point to a real warehouse relative path(`source_type: "local_knowledge_base"`) |
| References `sources/registry.json` Checked Source(Offline or online) | `source_verified` | `source_verified` or `partially_verified` | You must fill in a matching log. `source_id`,Normative title and HTTPS URL |
| This is an unregistered first-hand source check. | `source_verified` | `source_verified` or `partially_verified` | Online mode only available;Yes HTTPS URL with `accessed_at` Date.Don't use it already. `source_id` |
| External verification required but host offline and source not registered | `unverified_no_network` | `unverified_offline` | `sources: []`;Unregistered should not be used URL Intense verified |

`network_access_available` Record if the current host is connected;It does not erase previously verified sources from the registration form..Online mode does not represent all sources automatically Verify,Offline mode should not mark unregistered data as verified.`local_reference` You can only cite what actually exists. Knowledge Documentation,Can't get in. URL.

## 4. Refining `verification_angles`

Every research evidence should be exported 1~3 A specific engineering verification perspective(Like「Distinction NAVSIM Non-reactive pseudo-simulation and CARLA/Assessment of the boundaries of the interactive closed ring of a live vehicle」「Resolution PETR 3D Location Encoding with BEVFormer Thin BEV Sample structure and deployment differences」),For steps 9 Quote when generating high-profile questions and questioning strategies.
