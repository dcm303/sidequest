# Milestone 3.1 — Integrate Real Transcript Format and Real ICD-10 Vietnamese Catalog

You are working inside the existing `sidequest` repository.

The repository already contains a completed Milestone 3 workflow:

```text
Transcript
→ Extract enriched clinical facts
→ Detect missing fields
    ├── blocking fields missing
    │     → Generate clarification questions
    │     → Apply mock doctor answers
    │     → Re-extract facts
    │     → Detect missing fields again
    │
    └── complete enough
          → Generate SOAP
          → Retrieve ICD suggestions
          → END
```

Milestone 3 currently supports:

- JSON transcripts with predefined `turn_id`.
- Enriched clinical facts:
  - `category`;
  - `concept`;
  - `text`;
  - `assertion`;
  - `temporality`;
  - exact evidence quote.
- Deterministic grounding validation.
- Deterministic missing-field detection.
- One mock clarification round.
- SOAP generation from facts only.
- A small mock ICD catalog loaded entirely into LangGraph state.
- Deterministic ICD lookup from doctor-sourced Assessment facts.
- OpenAI/OpenRouter provider switching.
- Tests and evaluation from previous milestones.

A new `data/` directory has now been provided. It contains:

```text
data/
├── mock_data/
│   ├── DATA_DISCLAIMER.md
│   └── transcripts_txt/
│       ├── ENC-001.txt
│       ├── ENC-002.txt
│       ├── ...
│       └── ENC-024.txt
│
└── icd10/
    ├── README.md
    ├── raw/
    │   └── icd10_vi.xlsx
    └── processed/
        ├── icd10_vi.jsonl
        ├── icd10_vi.md
        ├── column_mapping.json
        ├── validation_report.json
        └── validation_report.md
```

The transcripts are synthetic/mock data.

The ICD catalog is a real processed ICD-10 Vietnamese catalog with approximately 15,843 records and is much larger and richer than the previous mock catalog.

Your task is to adapt the existing Milestone 3 implementation to this new data while preserving the current workflow and keeping the code understandable.

---

# 1. Primary goal

Upgrade Milestone 3 so that it can run this flow:

```text
TXT or JSON transcript
→ Parse and validate Transcript
→ Extract enriched clinical facts
→ Detect missing fields
    ├── blocking fields missing
    │     → Generate clarification questions
    │     → Apply mock doctor answers
    │     → Re-extract facts
    │     → Detect missing fields again
    │
    └── complete enough
          → Generate SOAP
          → Assess ICD coding eligibility
              ├── no codable diagnosis
              │     → complete without ICD suggestions
              │
              └── codable doctor Assessment
                    → Search real ICD index
                    → Apply coding safety rules
                    → Return ranked candidates
                    → complete
```

The central distinction must be:

```text
SOAP documentation completeness
≠
ICD coding readiness
```

A doctor statement such as:

```text
“Các biểu hiện hiện chưa gợi ý một nguyên nhân duy nhất.”
```

may be a valid SOAP Assessment and may satisfy documentation completeness.

However, it is not a sufficiently specific diagnosis for ICD coding.

The system must generate the SOAP draft but abstain from ICD lookup or return a `not_codable` result.

Do not force an ICD candidate for every encounter.

---

# 2. Preserve existing behavior

Before editing code:

1. Inspect the complete repository.
2. Read:
   - `PLAN.md`;
   - `PLAN_MILESTONE_3.md`;
   - `README.md`;
   - current schemas;
   - graph;
   - completeness module;
   - ICD module;
   - tests.
3. Run the current tests and record the baseline result.
4. Do not delete or silently disable existing Milestone 1–3 behavior.
5. Preserve JSON transcript support.
6. Preserve OpenAI/OpenRouter provider switching.
7. Preserve:
   - evidence grounding;
   - missing-field logic;
   - clarification loop;
   - maximum clarification rounds;
   - SOAP generation from facts only;
   - patient self-diagnosis restrictions.

Do not reset or discard unrelated user changes.

Do not rewrite the whole project.

Implement focused changes that adapt the current code to the provided data.

---

# 3. Scope boundaries

This remains part of Milestone 3.

Do not implement:

- Real LangGraph human interrupt.
- Checkpoint or resume.
- Doctor UI.
- FastAPI.
- Streamlit.
- Database-backed patient records.
- RAG over clinical documents.
- ICD API calls.
- LLM-generated ICD codes.
- Drug catalog lookup.
- Drug interaction checking.
- Diagnosis recommendation from symptoms.
- Claim-level SOAP verifier.
- Automatic repair loop.
- Candidate fact/resolver/reconciliation architecture.
- STT or audio processing.
- Fine-tuning.
- Vector database.
- Production authentication.
- Production clinical use.

The new ICD catalog is real data, but this application remains a demo/prototype.

Every ICD output must still require professional confirmation.

---

# 4. Environment

Use the existing Conda environment:

```text
p184-ai1
```

Python version:

```text
3.11
```

Use commands such as:

```bash
conda run -n p184-ai1 python --version
conda run -n p184-ai1 python -m pip install -r requirements.txt
conda run -n p184-ai1 python -m pytest -v
```

Do not install packages into global Python.

Prefer standard-library solutions where reasonable.

For the ICD search index, use Python’s built-in `sqlite3` with SQLite FTS5.

Do not add a vector database.

Avoid adding a large search framework.

---

# 5. New transcript input format

## 5.1 Existing JSON format

The system must continue supporting JSON transcripts:

```json
{
  "encounter_id": "ENC-001",
  "language": "vi",
  "segments": [
    {
      "turn_id": "D01",
      "speaker": "doctor",
      "text": "..."
    },
    {
      "turn_id": "P01",
      "speaker": "patient",
      "text": "..."
    }
  ]
}
```

## 5.2 New TXT format

The new transcripts use lines such as:

```text
Bác sĩ: Chào bác. Tôi xin xác nhận...
Bệnh nhân: Vâng, đúng rồi bác sĩ.
Bác sĩ: Hôm nay bác thấy trong người thế nào?
Bệnh nhân: Tôi đến khám vì mệt mỏi kéo dài nhiều ngày.
```

Implement support for these files.

Create a focused module, for example:

```text
src/clinical_agent/transcript_io.py
```

Suggested functions:

```python
def load_transcript(path: Path) -> Transcript:
    ...

def load_json_transcript(path: Path) -> Transcript:
    ...

def load_txt_transcript(path: Path) -> Transcript:
    ...
```

Do not create unnecessary classes.

---

# 6. TXT transcript parser rules

For `.txt` files:

## Encounter ID

Use the filename stem:

```text
ENC-001.txt
→ encounter_id = "ENC-001"
```

## Speaker mapping

Map:

```text
"Bác sĩ:"    → "doctor"
"Bệnh nhân:" → "patient"
```

Speaker labels must be matched explicitly.

Do not infer a speaker from the sentence content.

## Turn IDs

Generate deterministic IDs separately for each speaker:

```text
First doctor line  → D001
Second doctor line → D002

First patient line  → P001
Second patient line → P002
```

Use at least three digits because transcripts contain many turns.

The IDs must be stable across repeated parsing.

## Whitespace

- Read UTF-8.
- Strip outer whitespace.
- Ignore blank lines.
- Preserve the actual Vietnamese sentence content.
- Reject a nonempty line that does not start with a supported speaker prefix.
- Reject a line whose text becomes empty after removing the speaker prefix.

## Output

The parser must return the existing `Transcript` Pydantic object.

Example:

```json
{
  "encounter_id": "ENC-001",
  "language": "vi",
  "segments": [
    {
      "turn_id": "D001",
      "speaker": "doctor",
      "text": "Chào bác..."
    },
    {
      "turn_id": "P001",
      "speaker": "patient",
      "text": "Vâng..."
    }
  ]
}
```

Do not put transcript parsing inside a LangGraph LLM node.

Parsing is an input-boundary responsibility and must be deterministic.

---

# 7. Update the CLI

Update `main.py` so `--input` accepts:

```text
.json
.txt
```

Replace direct JSON parsing with:

```python
transcript = load_transcript(input_path)
```

Update CLI help text.

Example commands:

```bash
conda run -n p184-ai1 python -m clinical_agent.main \
  --input data/mock_data/transcripts_txt/ENC-001.txt \
  --output outputs/real_data/ENC-001.json
```

JSON input must still work:

```bash
conda run -n p184-ai1 python -m clinical_agent.main \
  --input data/cases/case_001_happy_path.json \
  --output outputs/result.json
```

Unsupported extensions must produce a clear error.

---

# 8. Expand the clinical fact categories carefully

The real transcripts contain information that is currently forced into `other`.

Extend the categories only as needed.

Add:

```text
past_medical_history
social_history
investigation
```

Keep the existing categories.

The resulting category set should be:

```python
FactCategory = Literal[
    "chief_complaint",
    "symptom",
    "duration",
    "past_medical_history",
    "medication",
    "allergy",
    "social_history",
    "vital_sign",
    "physical_exam",
    "assessment",
    "investigation",
    "plan",
    "other",
]
```

Use a type alias or a small shared constant to avoid repeating inconsistent category lists throughout the project.

Do not build a large ontology.

Do not add ICD, SNOMED or drug codes to clinical facts.

---

# 9. Update SOAP section mapping

Update deterministic SOAP category validation.

## Subjective

Allow:

```text
chief_complaint
symptom
duration
past_medical_history
medication
allergy
social_history
other
```

## Objective

Allow:

```text
vital_sign
physical_exam
```

## Assessment

Allow only:

```text
assessment
```

## Plan

Allow:

```text
investigation
plan
```

An investigation ordered by the doctor belongs in the Plan section for the current project.

Update tests accordingly.

---

# 10. Update the completeness template

Review:

```text
data/completeness/general_outpatient_v1.json
```

Keep the distinction:

- `chief_complaint`: blocking;
- `assessment`: blocking and doctor-sourced;
- `plan`: blocking and doctor-sourced;
- `allergy`: warning;
- `medication`: warning.

Update the Plan rule so it may be satisfied by:

```text
plan
investigation
```

A doctor’s investigation order or follow-up plan can satisfy the current plan-completeness requirement.

Do not require a confirmed diagnosis for SOAP completeness.

Any valid doctor-sourced Assessment can satisfy the Assessment completeness rule, including an undifferentiated assessment.

---

# 11. Add Assessment type

Extend `ClinicalFact` with an optional field:

```python
assessment_type: Literal[
    "confirmed_diagnosis",
    "working_diagnosis",
    "differential",
    "undifferentiated",
] | None = None
```

Add deterministic validation:

- If `category == "assessment"`, `assessment_type` is required.
- If `category != "assessment"`, `assessment_type` must be `None`.

Meaning:

## `confirmed_diagnosis`

The doctor explicitly states a diagnosis as established.

Example:

```text
“Chẩn đoán viêm phế quản cấp.”
```

## `working_diagnosis`

The doctor states a likely or provisional diagnosis.

Example:

```text
“Nghĩ nhiều đến viêm phế quản cấp.”
```

## `differential`

The doctor mentions a diagnosis only as something to consider or exclude.

Example:

```text
“Cần loại trừ viêm phổi.”
```

## `undifferentiated`

The doctor gives a clinical assessment but no specific diagnosis.

Example:

```text
“Các biểu hiện hiện chưa gợi ý một nguyên nhân duy nhất.”
```

Do not infer a diagnosis from symptoms to populate this field.

Do not convert a patient’s self-diagnosis into an Assessment.

---

# 12. Update the fact extraction prompt

Update `FACT_EXTRACTION_SYSTEM` so the LLM:

- Supports the new categories.
- Returns `assessment_type` for Assessment facts.
- Returns `assessment_type=null` for non-Assessment facts.
- Treats doctor investigation orders as `investigation`.
- Treats previous diagnosed conditions as `past_medical_history`.
- Treats smoking/alcohol/lifestyle information as `social_history`.
- Preserves:
  - negation;
  - uncertainty;
  - temporality;
  - exact evidence quote.
- Does not diagnose from symptoms.
- Does not turn patient beliefs into doctor Assessment.
- Does not turn differential diagnoses into confirmed diagnoses.
- Does not treat “chưa xác định nguyên nhân” as a diagnosis.

Provide concise examples in the prompt, including:

```text
Doctor:
“Các biểu hiện hiện chưa gợi ý một nguyên nhân duy nhất.”

Expected:
category = assessment
assessment_type = undifferentiated
```

And:

```text
Doctor:
“Cần loại trừ viêm phổi.”

Expected:
category = assessment
assessment_type = differential
```

And:

```text
Doctor:
“Tôi sẽ cho làm công thức máu và kiểm tra chức năng gan thận.”

Expected:
category = investigation
```

Keep the prompt readable.

Do not place the entire ICD catalog in any prompt.

---

# 13. Preserve evidence grounding

Continue validating:

```text
fact
→ evidence.turn_id
→ transcript segment
→ exact quote
```

Assessment, investigation and plan facts must be doctor-sourced.

Update `validate_fact_references()` so:

```text
assessment
investigation
plan
```

must reference doctor turns.

Do not allow an investigation or plan to be sourced only from a patient turn.

---

# 14. Add ICD eligibility as a separate step

The current implementation retrieves ICD candidates immediately after SOAP generation.

Insert a new deterministic node:

```text
assess_icd_eligibility
```

The node must use clinical facts, not SOAP prose.

Suggested output schemas:

```python
class AssessmentICDEligibility(BaseModel):
    assessment_fact_id: str
    assessment_type: Literal[
        "confirmed_diagnosis",
        "working_diagnosis",
        "differential",
        "undifferentiated",
    ]
    eligible: bool
    reason: str
    warning: str | None = None


class ICDEligibilityOutput(BaseModel):
    status: Literal[
        "eligible",
        "no_assessment",
        "not_codable",
    ]
    assessments: list[AssessmentICDEligibility]
```

Eligibility rules:

## Confirmed diagnosis

```text
confirmed_diagnosis
→ eligible
```

## Working diagnosis

```text
working_diagnosis
→ eligible
→ add warning that the diagnosis is provisional
```

## Differential

```text
differential
→ not eligible
```

## Undifferentiated

```text
undifferentiated
→ not eligible
```

## No doctor Assessment

```text
no Assessment
→ no_assessment
```

Do not call an LLM for eligibility.

Do not infer eligibility from symptom facts.

---

# 15. Update the graph

The graph should become:

```text
START
  ↓
extract_clinical_facts
  ↓
detect_missing_fields
  ├── blocking missing
  │      ↓
  │  generate_clarification_questions
  │      ↓
  │  apply_mock_clarification
  │      ↓
  │  extract_clinical_facts again
  │
  └── complete
         ↓
     generate_soap
         ↓
     assess_icd_eligibility
       ├── eligible
       │      ↓
       │  retrieve_icd_candidates
       │      ↓
       │  completed
       │
       └── not eligible / no assessment
              ↓
         complete_without_icd
              ↓
             END
```

Add state fields:

```python
icd_index_path: str
icd_eligibility: dict | None
```

Remove:

```python
icd_catalog: list[dict]
```

The real catalog must not be stored in LangGraph state.

The state should contain only a path or identifier for the ICD search index.

Keep the state understandable.

Do not introduce a dependency-injection framework.

---

# 16. Update workflow statuses

Keep existing statuses and add only what is needed.

Suggested statuses:

```text
initialized
facts_extracted
needs_clarification
clarification_questions_generated
clarification_applied
ready_for_soap
soap_generated
icd_not_codable
icd_search_ready
completed
incomplete
```

A case that generates SOAP but is not codable should finish successfully:

```json
{
  "workflow_status": "completed",
  "icd_eligibility": {
    "status": "not_codable"
  },
  "icd_suggestions": {
    "status": "not_codable",
    "suggestions": []
  }
}
```

Do not mark it as a workflow failure.

Abstaining from ICD suggestion can be correct behavior.

---

# 17. Replace the mock ICD runtime schema

The real JSONL records contain fields such as:

```text
record_id
record_type
code
code_normalized
name_vi
name_en
additional_coding_guidance_vi
additional_coding_guidance_en
chapter
block
three_character_group
parent_code
level
not_allowed_as_primary
discouraged_as_primary
requires_more_specific_code
mortality_only
female_specific
male_specific
search_text
```

Create a runtime Pydantic schema that supports the required fields.

Suggested minimum:

```python
class ICDCatalogEntry(BaseModel):
    record_id: str
    record_type: Literal[
        "three_character_group",
        "detailed_code",
    ]

    code: str
    code_normalized: str

    name_vi: str
    name_en: str

    additional_coding_guidance_vi: str | None = None
    additional_coding_guidance_en: str | None = None

    parent_code: str | None = None
    level: int

    not_allowed_as_primary: bool
    discouraged_as_primary: bool
    requires_more_specific_code: bool
    mortality_only: bool
    female_specific: bool
    male_specific: bool

    search_text: str
```

Do not load or retain the large `source_fields` object for normal retrieval.

Do not require the raw Excel file at runtime.

Use:

```text
data/icd10/processed/icd10_vi.jsonl
```

as the catalog source.

---

# 18. Build a SQLite FTS5 ICD index

The real JSONL catalog is too large to load into LangGraph state.

Create a module such as:

```text
src/clinical_agent/icd_index.py
```

Responsibilities:

1. Read JSONL line by line.
2. Validate each required record.
3. Build a SQLite database.
4. Store metadata and safety flags.
5. Create an FTS5 search table.
6. Search the index without loading the whole catalog into memory.

Suggested command:

```bash
conda run -n p184-ai1 python -m clinical_agent.icd_index \
  --source data/icd10/processed/icd10_vi.jsonl \
  --output data/icd10/index/icd10_fts.db
```

Create the output directory when missing.

The index build must be deterministic and idempotent.

Use a temporary database and atomic rename when rebuilding, so a failed rebuild does not corrupt an existing index.

Store at least:

```text
record_id
record_type
code
code_normalized
name_vi
name_en
additional coding guidance
parent_code
level
safety flags
search_text
```

Use SQLite FTS5 with a Unicode tokenizer.

Prefer:

```text
unicode61 remove_diacritics 2
```

or another tested Unicode configuration appropriate for Vietnamese text.

Implement text normalization using the standard library:

- casefold;
- whitespace normalization;
- punctuation normalization;
- optional accent-insensitive secondary comparison using `unicodedata`.

Do not introduce Elasticsearch, Qdrant or another external database.

---

# 19. ICD index metadata

Store index metadata in SQLite or a small adjacent JSON file.

Include:

```text
catalog_id
source_path
source_file_name
source_sha256 if available from provided validation metadata
record_count
detailed_code_count
three_character_group_count
built_at
schema_version
```

Read available information from:

```text
data/icd10/README.md
data/icd10/processed/validation_report.json
data/icd10/processed/column_mapping.json
```

Do not invent:

- source URL;
- license;
- publisher;
- retrieval date;
- official catalog version.

When these values are unavailable, record them as unknown or omit them.

Do not claim stronger provenance than the files support.

---

# 20. ICD candidate generation strategy

Do not keep the old strategy unchanged.

The previous small-catalog logic using only substring matching, `SequenceMatcher` and Jaccard is not sufficient for this catalog.

Implement a two-stage deterministic retrieval process.

## Stage 1 — Candidate generation

Support:

1. Exact ICD code match.
2. Exact normalized code match.
3. Exact normalized Vietnamese name match.
4. FTS5/BM25 search over:
   - `name_vi`;
   - `name_en`;
   - coding guidance;
   - `search_text`.
5. Retrieve a reasonable candidate pool, such as top 30–50 records.

## Stage 2 — Post-ranking

Re-rank using simple deterministic signals:

- exact name match;
- phrase coverage;
- token coverage;
- record type;
- code specificity;
- FTS score;
- coding safety flags.

Prefer detailed codes over three-character groups when both match and the detailed code is supported by the query.

Do not use an LLM to invent, generate or recall ICD codes.

Every returned code must exist in the index.

---

# 21. ICD coding safety rules

Apply the following rules after candidate generation.

## `mortality_only`

For the current outpatient workflow:

```text
mortality_only = true
→ exclude from suggestions
```

## `not_allowed_as_primary`

```text
not_allowed_as_primary = true
→ do not return as a normal primary candidate
```

It may be omitted entirely from output for this milestone.

## `discouraged_as_primary`

```text
discouraged_as_primary = true
→ retain only when otherwise relevant
→ lower ranking
→ add warning
```

## `requires_more_specific_code`

A three-character group or broad code with this flag must not be presented as a final specific code.

It may be returned as a group-level guidance result with:

```text
requires_more_specific_code
```

warning.

When this is the best result, use:

```text
status = "insufficient_specificity"
```

Do not pretend the group code is a final coding decision.

## Sex-specific codes

For:

```text
female_specific
male_specific
```

Do not infer sex from:

- name;
- title;
- linguistic style.

If explicit trusted sex metadata is unavailable, retain only with:

```text
requires_demographic_confirmation
```

warning, or down-rank it.

Do not automatically reject solely because sex is unknown, but never present it without the warning.

---

# 22. New ICD output schema

Replace the mock candidate shape with richer output.

Suggested candidate:

```python
class ICDCandidate(BaseModel):
    record_id: str
    code: str
    code_normalized: str
    name_vi: str
    name_en: str
    record_type: Literal[
        "three_character_group",
        "detailed_code",
    ]
    level: int
    parent_code: str | None

    score: float
    matched_field: str
    matched_text: str | None

    coding_warnings: list[str]
    requires_doctor_confirmation: Literal[True] = True
```

Suggested per-Assessment result:

```python
class AssessmentICDSuggestion(BaseModel):
    assessment_fact_id: str
    assessment_text: str
    assessment_type: str

    status: Literal[
        "matched",
        "no_confident_match",
        "insufficient_specificity",
        "not_codable",
    ]

    candidates: list[ICDCandidate]
```

Overall output:

```python
class ICDSuggestionsOutput(BaseModel):
    status: Literal[
        "matched",
        "no_assessment",
        "not_codable",
        "insufficient_specificity",
        "no_confident_match",
    ]

    suggestions: list[AssessmentICDSuggestion]

    catalog_id: str
    catalog_record_count: int

    disclaimer: str
```

Every candidate must require doctor confirmation.

---

# 23. Disclaimer changes

Remove claims that the catalog itself is mock.

Use a disclaimer similar to:

```text
Danh mục ICD được sử dụng để tìm kiếm ứng viên mã. Kết quả chỉ là gợi ý kỹ thuật trong môi trường demo và phải được bác sĩ hoặc nhân viên mã hóa có thẩm quyền kiểm tra trước khi sử dụng.
```

Keep a separate reminder that the transcripts are synthetic.

Do not state that the ICD catalog is production-approved.

Do not state that the source provenance or license is complete unless supported by the provided metadata.

---

# 24. Update the ICD node

The ICD retrieval node must:

1. Read `icd_eligibility`.
2. Receive only eligible doctor-sourced Assessment facts.
3. Open/query the SQLite index using `icd_index_path`.
4. Retrieve ranked candidates.
5. Apply safety filters.
6. Return structured suggestions.
7. Never put the full catalog in state.
8. Never return a code not found in the index.
9. Preserve the Assessment fact ID.
10. Include catalog metadata in the result.

Use cached connections or cached index metadata where useful, but keep implementation simple.

Do not create a large repository/service architecture.

---

# 25. Update the CLI for ICD data

Replace or deprecate:

```text
--icd-catalog <mock JSON array>
```

Add:

```text
--icd-jsonl
--icd-index
--rebuild-icd-index
```

Suggested defaults:

```text
--icd-jsonl data/icd10/processed/icd10_vi.jsonl
--icd-index data/icd10/index/icd10_fts.db
```

Behavior:

- If the index exists and rebuild is not requested, reuse it.
- If the index is missing, build it from JSONL.
- If `--rebuild-icd-index` is set, rebuild it.
- Give clear errors for missing or invalid files.
- Do not rebuild the index on every run.

Example:

```bash
conda run -n p184-ai1 python -m clinical_agent.main \
  --input data/mock_data/transcripts_txt/ENC-001.txt \
  --output outputs/real_data/ENC-001.json \
  --icd-jsonl data/icd10/processed/icd10_vi.jsonl \
  --icd-index data/icd10/index/icd10_fts.db
```

---

# 26. Expected behavior for the new transcripts

Do not expect every transcript to produce an ICD candidate.

For a transcript such as `ENC-001.txt`, the doctor says that the findings do not yet indicate a single cause and orders tests.

Expected high-level behavior:

```text
Transcript parses successfully
→ facts extracted
→ Assessment can be classified as undifferentiated
→ completeness may pass
→ SOAP generated
→ ICD eligibility = not_codable
→ no ICD candidate fabricated
→ workflow completed
```

This is a successful result.

Do not treat `not_codable` as a pipeline error.

For a synthetic or clarified case with a doctor-confirmed diagnosis:

```text
Assessment = confirmed_diagnosis
→ ICD eligibility = eligible
→ real ICD index searched
→ ranked candidates returned
```

---

# 27. Batch validation for all 24 transcripts

Add a lightweight dataset validation command or module.

For example:

```text
src/clinical_agent/validate_dataset.py
```

It must deterministically:

- Discover `ENC-*.txt`.
- Parse every file.
- Validate unique encounter IDs.
- Validate every nonempty line.
- Count doctor and patient turns.
- Confirm stable turn ID generation.
- Produce a JSON summary.

Example command:

```bash
conda run -n p184-ai1 python -m clinical_agent.validate_dataset \
  --input-dir data/mock_data/transcripts_txt \
  --output outputs/dataset_validation.json
```

The report should include:

```json
{
  "total_files": 24,
  "valid_files": 24,
  "invalid_files": 0,
  "total_segments": 0,
  "doctor_segments": 0,
  "patient_segments": 0,
  "errors": []
}
```

Populate actual values during execution.

Do not hard-code the expected counts in implementation.

The validation command must not call an LLM.

---

# 28. Optional batch pipeline runner

Add a simple batch runner only if it remains easy to understand.

Suggested command:

```bash
conda run -n p184-ai1 python -m clinical_agent.batch_run \
  --input-dir data/mock_data/transcripts_txt \
  --output-dir outputs/real_data \
  --limit 3
```

Requirements:

- Process files in filename order.
- Support `--limit`.
- Save one JSON output per encounter.
- Continue to the next case when one case fails.
- Produce a batch summary.
- Clearly indicate that real LLM calls may incur cost.

Do not make batch execution part of normal tests.

This runner is optional; dataset parsing validation is required.

---

# 29. Evaluation strategy

Do not fabricate ground truth for all 24 transcripts.

The new dataset does not include complete gold labels for:

- clinical facts;
- SOAP;
- missing fields;
- ICD eligibility;
- ICD codes.

Therefore:

- Do not report extraction accuracy or ICD accuracy without manually validated labels.
- Do not auto-generate expected labels and treat them as ground truth.
- Keep the existing synthetic evaluation suite.
- Add deterministic structural validation for the new dataset.
- Add a clearly marked manual-review report for real-data runs.

A real-data run report may include:

```text
encounter_id
workflow_status
fact_count
missing blocking fields
missing warnings
assessment types
ICD eligibility status
ICD candidate codes
manual_review_required = true
```

---

# 30. Tests

Preserve all existing tests.

Add tests in focused files.

## Transcript input tests

Test:

- JSON transcript loading still works.
- TXT parsing works.
- Correct Vietnamese speaker mapping.
- Stable `D001`, `P001` IDs.
- Blank lines are ignored.
- Unknown speaker line is rejected.
- Empty utterance is rejected.
- Encounter ID comes from filename.
- All 24 provided transcript files parse successfully.

## Fact schema tests

Test:

- New categories are accepted.
- Invalid category is rejected.
- Assessment requires `assessment_type`.
- Non-Assessment rejects non-null `assessment_type`.
- Investigation must be doctor-sourced.
- Plan section accepts investigation facts.
- Subjective accepts medical/social history facts.

## Completeness tests

Test:

- Undifferentiated doctor Assessment satisfies SOAP completeness.
- Differential doctor Assessment satisfies SOAP completeness.
- Neither necessarily satisfies ICD eligibility.
- Investigation can satisfy the Plan completeness rule.

## ICD eligibility tests

Test:

- Confirmed diagnosis is eligible.
- Working diagnosis is eligible with warning.
- Differential is not codable.
- Undifferentiated assessment is not codable.
- No Assessment produces `no_assessment`.
- Patient self-diagnosis does not become eligible.

## ICD index tests

Use a tiny test JSONL fixture, not the full 53 MB file.

Test:

- Index builds.
- Rebuilding is deterministic.
- Exact code lookup works.
- Normalized code lookup works.
- Vietnamese exact-name lookup works.
- FTS query returns only indexed codes.
- No candidate code is invented.
- Index metadata record count is correct.
- Invalid JSONL fails clearly.
- Duplicate `record_id` or code handling is deterministic.

## ICD safety tests

Test:

- `mortality_only` candidate is excluded.
- `not_allowed_as_primary` candidate is excluded.
- `discouraged_as_primary` gets warning/down-ranking.
- `requires_more_specific_code` returns insufficient-specificity behavior.
- Sex-specific candidate gets demographic-confirmation warning.
- Detailed code is preferred over its broad parent when appropriate.

## Graph routing tests

Using fake LLM outputs, test:

- Complete transcript → SOAP → eligibility.
- Undifferentiated Assessment → completed without ICD.
- Differential Assessment → completed without ICD.
- Confirmed diagnosis → ICD retrieval.
- Working diagnosis → ICD retrieval with warning.
- Missing blocking field → clarification loop.
- Clarification resolves missing field → SOAP and eligibility.
- Clarification remains incomplete → no SOAP.
- Full ICD catalog is never present in state.
- SOAP still receives only facts.
- ICD receives only eligible doctor-sourced Assessment facts.

## Dataset validation tests

Test the deterministic validation module independently.

---

# 31. Performance and memory requirements

The implementation must not:

- Read the entire ICD JSONL into LangGraph state.
- Serialize the full catalog into output.
- Pass the catalog to the LLM.
- Rebuild the index on every run.
- Load the raw Excel file for normal execution.

The index builder may stream JSONL records.

Search should query SQLite and return only a small candidate set.

Document the index size and build duration observed on the local machine, but do not promise performance not measured.

---

# 32. Output format

The final output JSON should include:

```json
{
  "transcript": {},
  "clinical_facts": {},
  "missing_fields": [],
  "has_blocking_missing_fields": false,
  "clarification_questions": [],
  "clarification_round": 0,
  "soap_output": {},
  "icd_eligibility": {
    "status": "not_codable",
    "assessments": []
  },
  "icd_suggestions": {
    "status": "not_codable",
    "suggestions": [],
    "catalog_id": "...",
    "catalog_record_count": 15843,
    "disclaimer": "..."
  },
  "workflow_status": "completed"
}
```

The actual catalog count must come from the built index, not from a hard-coded value.

For eligible cases, include candidates with safety warnings.

Do not include the full catalog.

---

# 33. README updates

Update README with:

## New data layout

Explain:

```text
data/mock_data/transcripts_txt
data/icd10/processed/icd10_vi.jsonl
data/icd10/index/icd10_fts.db
```

## Transcript formats

Document JSON and TXT support.

## Dataset validation

Document the deterministic validation command.

## ICD index build

Document explicit index-building command.

## Running one real-data transcript

Provide a concrete command for `ENC-001.txt`.

## Correct abstention

Explain:

```text
SOAP can be generated while ICD status is not_codable.
```

## Safety

State clearly:

- transcripts are synthetic;
- ICD catalog search is deterministic;
- ICD results are suggestions;
- doctor/coder confirmation is mandatory;
- no diagnosis is inferred from symptoms;
- no code is generated outside the catalog;
- catalog provenance/licensing must be verified before non-demo use.

## Current limitations

Include:

- no real doctor interrupt;
- no checkpoint;
- no semantic SOAP verifier;
- no manually validated gold labels for all 24 cases;
- no production coding validation;
- no drug lookup.

---

# 34. Code quality

Keep the project understandable.

Use functions where functions are enough.

Do not introduce:

- abstract repository interfaces;
- dependency-injection containers;
- service locators;
- factory class hierarchies;
- unnecessary design patterns.

Reasonable new modules are:

```text
transcript_io.py
icd_index.py
validate_dataset.py
```

Modify existing:

```text
schemas.py
prompts.py
completeness.py
graph.py
icd.py
main.py
evaluate.py
README.md
tests/
```

Avoid files that mix parsing, graph routing and ICD retrieval in one place.

Use:

- type hints;
- docstrings for major functions;
- clear errors;
- UTF-8;
- no secrets;
- no silent exception swallowing.

---

# 35. Verification commands

Run at minimum:

```bash
conda run -n p184-ai1 python --version
conda run -n p184-ai1 python -m pip install -r requirements.txt
conda run -n p184-ai1 python -m pytest -v
```

Validate all transcripts:

```bash
conda run -n p184-ai1 python -m clinical_agent.validate_dataset \
  --input-dir data/mock_data/transcripts_txt \
  --output outputs/dataset_validation.json
```

Build the ICD index:

```bash
conda run -n p184-ai1 python -m clinical_agent.icd_index \
  --source data/icd10/processed/icd10_vi.jsonl \
  --output data/icd10/index/icd10_fts.db
```

Run one transcript:

```bash
conda run -n p184-ai1 python -m clinical_agent.main \
  --input data/mock_data/transcripts_txt/ENC-001.txt \
  --output outputs/real_data/ENC-001.json \
  --icd-jsonl data/icd10/processed/icd10_vi.jsonl \
  --icd-index data/icd10/index/icd10_fts.db
```

Run an existing JSON case to confirm backward compatibility:

```bash
conda run -n p184-ai1 python -m clinical_agent.main \
  --input data/cases/case_001_happy_path.json \
  --output outputs/backward_compatibility.json
```

If real LLM credentials are unavailable:

- Run all deterministic tests.
- Run graph tests with fake LLM.
- Build and query the real ICD index.
- Validate all 24 transcripts.
- Report clearly that a real end-to-end LLM run was not executed.

Do not claim a command passed unless it was actually run.

---

# 36. Required demonstrations

Provide evidence for at least these scenarios.

## Scenario A — Real transcript, undifferentiated Assessment

Using one provided TXT transcript such as `ENC-001.txt`:

Expected:

```text
TXT parsing works
SOAP generated
ICD eligibility is not_codable
No fabricated ICD code
Workflow completed
```

The exact LLM facts may vary, but the system must preserve the distinction between documentation and coding.

## Scenario B — Confirmed diagnosis

Use an existing synthetic JSON case or create a small test fixture with an explicit doctor-confirmed diagnosis.

Expected:

```text
ICD eligibility = eligible
real catalog queried
returned codes exist in SQLite index
doctor confirmation required
```

## Scenario C — Missing fields

Use an existing clarification case.

Expected:

```text
missing fields detected
mock clarification appended as doctor turns
facts re-extracted
SOAP generated only when blocking fields resolved
```

## Scenario D — No confident ICD result

Expected:

```text
no candidate fabricated
status = no_confident_match
```

## Scenario E — Broad group requiring specificity

Expected:

```text
broad three-character group detected
status = insufficient_specificity
warning returned
not presented as final specific code
```

---

# 37. Definition of Done

Milestone 3.1 is complete when:

1. Existing JSON transcripts still work.
2. All 24 TXT transcripts parse successfully.
3. TXT parser creates deterministic turn IDs.
4. The enriched fact schema supports the new categories.
5. Assessment facts include `assessment_type`.
6. SOAP completeness remains separate from ICD eligibility.
7. Undifferentiated/differential Assessment can appear in SOAP without triggering forced ICD coding.
8. The graph contains an ICD eligibility node and route.
9. The real ICD JSONL can be indexed.
10. The full ICD catalog is not stored in graph state.
11. SQLite FTS search returns only catalog-backed codes.
12. Coding safety flags affect filtering/ranking/output.
13. Broad codes requiring specificity are not treated as final codes.
14. Patient self-diagnosis is never used for coding.
15. Every ICD candidate requires doctor confirmation.
16. The application can abstain safely.
17. Existing Milestone 3 missing-field and clarification behavior remains functional.
18. All tests pass.
19. README reflects the actual implementation.
20. No `.env`, API key, generated large index or runtime outputs are accidentally committed unless intentionally documented.

Add the generated ICD SQLite index to `.gitignore` unless the repository intentionally tracks generated indexes.

---

# 38. Git hygiene

Before modifying:

```bash
git status
git log -3 --oneline
```

After implementation:

```bash
git status
git diff --stat
```

Do not commit:

- `.env`;
- API keys;
- Python caches;
- pytest caches;
- generated outputs;
- generated SQLite index unless intentionally required;
- temporary index files.

After all verification passes, create one focused commit such as:

```text
feat: integrate txt transcripts and real icd catalog
```

Do not commit before verification.

---

# 39. Final response format

After implementation, report:

## Summary

Explain the new real-data flow.

## Files changed

List new and modified files.

## Transcript integration

Explain:

```text
TXT line
→ speaker mapping
→ deterministic turn ID
→ Transcript schema
```

## Clinical fact changes

List new categories and `assessment_type`.

## Graph changes

Show the final graph and the new ICD eligibility route.

## ICD integration

Explain:

- JSONL indexing;
- SQLite FTS;
- ranking;
- safety filters;
- abstention;
- catalog metadata.

## Commands run

List exact commands and actual outcomes.

## Test results

Report exact passed/failed counts.

## Dataset validation

Report:

- files found;
- valid files;
- segments;
- parser errors.

## ICD index result

Report:

- indexed record count;
- record-type counts;
- index path;
- index size;
- build duration if measured.

## Demo outcomes

Report at least:

- one real TXT transcript;
- one eligible ICD case;
- one abstention case;
- one clarification case.

## Known limitations

Be honest about:

- no manually validated clinical ground truth;
- no production coding validation;
- incomplete provenance if source metadata does not contain URL/license;
- no real doctor interaction.

Do not add features outside this specification.