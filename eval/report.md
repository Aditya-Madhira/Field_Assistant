# Retrieval evaluation

## 0. Text encoder choice (dense only, semantic queries)

### Encoder

| Mode | Chunks truncated % | R@1 | R@3 | MRR |
|---|---|---|---|---|
| arctic-embed-s (512 tok) | 0.0 | 0.909 | 1.0 | 0.955 |
| SigLIP text (64 tok) | 55.3 | 0.5 | 0.818 | 0.636 |
| CLIP text (77 tok) | 61.7 | 0.409 | 0.773 | 0.577 |

## 1. Text only

### Semantic symptom questions — 22 queries

| Mode | R@1 | R@3 | R@5 | MRR | WrongEq@3 |
|---|---|---|---|---|---|
| dense | 0.909 | 1.0 | 1.0 | 0.955 | 0.061 |
| bm25 | 0.727 | 0.955 | 1.0 | 0.845 | 0.152 |
| hybrid | 0.864 | 1.0 | 1.0 | 0.932 | 0.076 |
| dense_rerank | 0.909 | 1.0 | 1.0 | 0.955 | 0.061 |
| hybrid_rerank | 0.909 | 1.0 | 1.0 | 0.955 | 0.061 |

Final context (hybrid_rerank, threshold 0.05): avg 2.273 chunks, precision 0.716, correct chunk kept 0.909

### Keyword queries (fault codes / part numbers, no equipment named) — 12 queries

| Mode | R@1 | R@3 | R@5 | MRR | WrongEq@3 |
|---|---|---|---|---|---|
| dense | 0.75 | 0.917 | 0.917 | 0.833 | 0.361 |
| bm25 | 1.0 | 1.0 | 1.0 | 1.0 | 0.111 |
| hybrid | 0.917 | 1.0 | 1.0 | 0.958 | 0.278 |
| dense_rerank | 0.917 | 1.0 | 1.0 | 0.958 | 0.25 |
| hybrid_rerank | 0.917 | 1.0 | 1.0 | 0.958 | 0.25 |

Final context (hybrid_rerank, threshold 0.05): avg 2.083 chunks, precision 0.787, correct chunk kept 1.0

## 2. Image only (photo, no text)

### Photo -> equipment, image, manual chunks

| Mode | Equipment accepted & correct | Best guess correct | Correct image top-1 | Chunks from right equipment | Flagged unsure |
|---|---|---|---|---|---|
| real held-out photos | 0.875 | 0.875 | 0.875 | 0.875 | 0.125 |
| simulated phone photos | 0.833 | 1.0 | 1.0 | 0.833 | 0.167 |

Distractor photos (forklift, conveyor — not in our fleet) flagged as unrecognised: 2/2

| Photo | Expected | Best guess | Confidence | Zero-shot prob | Accepted |
|---|---|---|---|---|---|
| AQF-CP200_1.jpg | AQF-CP200 | AQF-CP200 | 0.742 | 0.5701 | True |
| AQF-CP200_2.jpg | AQF-CP200 | AQF-CP200 | 0.613 | 0.9301 | True |
| CMP-RS75_1.jpg | CMP-RS75 | CMP-RS75 | 0.681 | 0.5506 | True |
| CMP-RS75_2.jpg | CMP-RS75 | AQF-CP200 | 0.445 | 0.0607 | False |
| CLM-RTU15_1.jpg | CLM-RTU15 | CLM-RTU15 | 0.854 | 0.9912 | True |
| CLM-RTU15_2.jpg | CLM-RTU15 | CLM-RTU15 | 0.989 | 0.8867 | True |
| VLT-DG500_1.jpg | VLT-DG500 | VLT-DG500 | 0.823 | 0.9376 | True |
| VLT-DG500_2.jpg | VLT-DG500 | VLT-DG500 | 0.784 | 0.5107 | True |
| NONE_1.jpg | None | CMP-RS75 | 0.47 | 0.0003 | False |
| NONE_2.jpg | None | CLM-RTU15 | 0.405 | 0.0 | False |

## 3. Image + text (vague question + photo)

### 54 photo+question cases (8 real held-out photos)

| Mode | R@1 | R@3 | R@5 | MRR | WrongEq@3 |
|---|---|---|---|---|---|
| text only (no photo) | 0.37 | 0.667 | 0.815 | 0.537 | 0.654 |
| photo + hybrid | 0.741 | 0.833 | 0.926 | 0.796 | 0.08 |
| photo + hybrid_rerank | 0.833 | 0.907 | 0.944 | 0.878 | 0.068 |

Final context (photo + hybrid_rerank): avg 4.648 chunks, precision 0.275, correct chunk kept 0.944, correct image 0.926

Distractor photo + text: flagged needs_confirmation 2/2 (search then runs unfiltered instead of forcing the wrong manual)

## 4. Cross-source: manual + voice note + photo together

8 queries: manual section in results 1.0, voice note in results 1.0, right photo 1.0, all three together 1.0

| Query | Photo | Manual | Voice note | Photo match | Returned (id, modality) |
|---|---|---|---|---|---|
| how did we fix oil getting into the air lines last time | CMP-RS75_1.jpg | yes | yes | yes | CMP-RS75#symptom-1 (text), VN-003 (audio_transcript), CMP-RS75#pm (text), CMP-RS75#parts (text), CMP-RS75#fault-E01 (text), IMG-CMP-RS75-3 (image), IMG-CMP-RS75-2 (image) |
| pump seal leaking, what did the tech do last time | AQF-CP200_2.jpg | yes | yes | yes | AQF-CP200#symptom-1 (text), VN-001 (audio_transcript), AQF-CP200#pm (text), AQF-CP200#symptom-4 (text), VN-002 (audio_transcript), IMG-AQF-CP200-1 (image), IMG-AQF-CP200-3 (image) |
| E01 tripping again | CMP-RS75_1.jpg | yes | yes | yes | VN-004 (audio_transcript), CMP-RS75#fault-E01 (text), CMP-RS75#fault-E04 (text), CMP-RS75#fault-E07 (text), VN-003 (audio_transcript), IMG-CMP-RS75-3 (image), IMG-CMP-RS75-2 (image) |
| water dripping through the ceiling below the roof unit | - | yes | yes | yes | CLM-RTU15#symptom-1 (text), VN-005 (audio_transcript), IMG-CLM-RTU15-1 (image), IMG-CLM-RTU15-2 (image) |
| heater won't light, showing IGN3 | CLM-RTU15_1.jpg | yes | yes | yes | VN-006 (audio_transcript), CLM-RTU15#fault-IGN3 (text), CLM-RTU15#pm (text), CLM-RTU15#parts (text), CLM-RTU15#overview (text), IMG-CLM-RTU15-2 (image), IMG-CLM-RTU15-1 (image) |
| genset didn't start during the weekly exercise | VLT-DG500_1.jpg | yes | yes | yes | VN-007 (audio_transcript), VLT-DG500#pm (text), VLT-DG500#fault-FTS (text), VLT-DG500#parts (text), VLT-DG500#safety (text), IMG-VLT-DG500-2 (image), IMG-VLT-DG500-3 (image) |
| black smoke when the load comes on | VLT-DG500_2.jpg | yes | yes | yes | VN-008 (audio_transcript), VLT-DG500#symptom-2 (text), VLT-DG500#symptom-3 (text), VLT-DG500#safety (text), VLT-DG500#fault-W-08 (text), IMG-VLT-DG500-2 (image), IMG-VLT-DG500-3 (image) |
| gravel noise at the pump inlet | - | yes | yes | yes | VN-002 (audio_transcript), AQF-CP200#symptom-2 (text), IMG-AQF-CP200-1 (image), IMG-AQF-CP200-2 (image) |

## Rank-1 failures of the full pipeline

- [CMP-RS75_1.jpg] "which spare parts fit this unit" → expected `CMP-RS75#parts`, got `['CMP-RS75#safety', 'CMP-RS75#parts']` (equipment: CMP-RS75, conf 0.681)
- [CMP-RS75_2.jpg] "it's leaking, there's a puddle underneath" → expected `CMP-RS75#symptom-1`, got `['CLM-RTU15#symptom-1']` (equipment: AQF-CP200, conf 0.445)
- [CMP-RS75_2.jpg] "shut down because it got too hot" → expected `CMP-RS75#fault-E01`, got `['AQF-CP200#symptom-3', 'VLT-DG500#fault-SD-34']` (equipment: AQF-CP200, conf 0.445)
- [CMP-RS75_2.jpg] "what's the maintenance schedule for this" → expected `CMP-RS75#pm`, got `['VLT-DG500#pm', 'CMP-RS75#pm']` (equipment: AQF-CP200, conf 0.445)
- [CMP-RS75_2.jpg] "which spare parts fit this unit" → expected `CMP-RS75#parts`, got `['CLM-RTU15#parts']` (equipment: AQF-CP200, conf 0.445)
- [CLM-RTU15_1.jpg] "shut down because it got too hot" → expected `CLM-RTU15#fault-HP1`, got `['CLM-RTU15#fault-IGN3', 'CLM-RTU15#fault-IGN3']` (equipment: CLM-RTU15, conf 0.854)
- [CLM-RTU15_1.jpg] "what are the specs on this" → expected `CLM-RTU15#overview`, got `['CLM-RTU15#fault-IGN3', 'CLM-RTU15#overview']` (equipment: CLM-RTU15, conf 0.854)
- [CLM-RTU15_2.jpg] "shut down because it got too hot" → expected `CLM-RTU15#fault-HP1`, got `['CLM-RTU15#fault-IGN3', 'CLM-RTU15#fault-IGN3']` (equipment: CLM-RTU15, conf 0.989)
- [CLM-RTU15_2.jpg] "what are the specs on this" → expected `CLM-RTU15#overview`, got `['CLM-RTU15#fault-IGN3', 'CLM-RTU15#overview']` (equipment: CLM-RTU15, conf 0.989)
- [text] "compressor keeps turning on and off every few seconds" → expected `CMP-RS75#symptom-2`, got `['CMP-RS75#pm']`
- [text] "genset overheated and tripped on coolant temp" → expected `VLT-DG500#fault-SD-34`, got `['CMP-RS75#fault-E01']`
- [text] "VLT-BAT-31 battery" → expected `VLT-DG500#parts`, got `['VLT-DG500#fault-FTS', 'VLT-DG500#parts']`
