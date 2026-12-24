# Sources and Verification Status

Accessed: **2026-12-24** (unless a different date is stated). Every URL below was fetched or status-checked on that date; see per-entry notes. Re-verify before citing after this date, especially 2026 preprints.

## Confidence labels

| Label | Meaning |
|---|---|
| **[A]** | arXiv metadata **and abstract** fetched directly from the arXiv API (`export.arxiv.org/api/query`) on 2026-12-24; the `arxiv.org/abs/...` page returned HTTP 200 to a direct request. |
| **[B]** | Web page returned HTTP 200 and title/description (or documented content) was reviewed; no full audit of the product or documentation. |
| **[C]** | Secondary or limited source (e.g. Wikipedia, landing-page title only); background use only. |
| **[S]** | Sarvam vendor documentation fetched on 2026-12-24 and used to implement `src/jugaad/sarvam.py`. Live API behavior is still unverified. |

No live Sarvam API call was made. No page was retrieved through a search engine for the final source list — direct URLs only, because the `websearch` tool returned HTTP 402 and DuckDuckGo HTML was bot-blocked during this research (details in [README.md](README.md) and [RESEARCH_NOTES.md](RESEARCH_NOTES.md)).

---

## A. Controlled natural languages and natural-language programming

| ID | Source | Link | Status |
|---|---|---|---|
| S1 | Kuhn, T. (2014). *A Survey and Classification of Controlled Natural Languages.* Computational Linguistics; ACL Anthology J14-1005. | https://aclanthology.org/J14-1005/ | **[B]** ACL page HTTP 200; title confirmed. The MIT Press DOI `https://doi.org/10.1162/COLI_a_00168` returned HTTP 403 to `curl` on 2026-12-24. Not fetched as full text. |
| S2 | Feuto Njonko, P. B., Cardey, S., Greenfield, P., El Abed, W. (2014). *RuleCNL: A Controlled Natural Language for Business Rule Specifications.* arXiv:1406.2096. | https://arxiv.org/abs/1406.2096 | **[A]** |
| S3 | Hu, L. (2025). *Linguine: A Natural-Language Programming Language with Formal Semantics and a Clean Compiler Pipeline.* arXiv:2506.08396. | https://arxiv.org/abs/2506.08396 | **[A]** |

## B. LLM → DSL / business rules and SMT verification

| ID | Source | Link | Status |
|---|---|---|---|
| S4 | Desmond, M., Duesterwald, E., Isahagian, V., Muthusamy, V. (2022). *A No-Code Low-Code Paradigm for Authoring Business Automations Using Natural Language.* arXiv:2207.10648. | https://arxiv.org/abs/2207.10648 | **[A]** |
| S5 | Tafese, J., Hooshyar, M., Bayless, S., Feng, N., Gurfinkel, A. (2026). *Verifiable Checks for Business Rule Consistency* (SIRNA). arXiv:2608.00396 (submitted 2026-08-01). | https://arxiv.org/abs/2608.00396 | **[A]** Recent preprint; verify peer-review status before relying on it. |
| S6 | Mosthaf, M. M., Wąsowski, A. (2024). *From a Natural to a Formal Language with DSL Assistant.* arXiv:2408.09766. | https://arxiv.org/abs/2408.09766 | **[A]** |
| S7 | Microsoft Learn. *Copilot in Power Automate.* | https://learn.microsoft.com/en-us/power-automate/copilot-overview | **[B]** HTTP 200; HTML title confirmed. Product documentation, not independently tested. |
| S10 | AWS IAM User Guide. *Access Analyzer policy validation.* | https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-policy-validation.html | **[B]** HTTP 200; documentation page exists. |

## C. SMT-based policy analysis at industrial scale

| ID | Source | Link | Status |
|---|---|---|---|
| S8 | Backes, J., et al. (2018). *Semantic-based automated reasoning for AWS access policies using SMT.* Amazon Science. | https://www.amazon.science/publications/semantic-based-automated-reasoning-for-aws-access-policies-using-smt | **[B]** HTTP 200; publication year 2018 and title confirmed from page metadata. |
| S9 | Amazon Science (2022). *A billion SMT queries a day.* | https://www.amazon.science/publications/a-billion-smt-queries-a-day | **[B]** HTTP 200; publication year 2022 and title confirmed from page metadata. |

## D. IoT / trigger-action rule conflict detection and LLM reasoning limits

| ID | Source | Link | Status |
|---|---|---|---|
| S11 | Cheng, Y., Xu, M., Zhang, Y., Li, K., Wang, R., Yang, L. (2024). *AutoIoT: Automated IoT Platform Using Large Language Models.* arXiv:2411.10665. | https://arxiv.org/abs/2411.10665 | **[A]** |
| S12 | Huang, B., Chaki, D., Bouguettaya, A., Lam, K.-Y. (2023). *A Survey on Conflict Detection in IoT-based Smart Homes.* arXiv:2310.04447. | https://arxiv.org/abs/2310.04447 | **[A]** |
| S13 | Quantrill, J., Khajehnouri, N., Guo, Z., Alalfi, M. H. (2026). *Cracking IoT Security: Can LLMs Outsmart Static Analysis Tools?* arXiv:2601.00559 (submitted 2026-01-02). | https://arxiv.org/abs/2601.00559 | **[A]** Recent preprint. |

## E. NL → formal logic, intent-based networking, conversational/voice programming

| ID | Source | Link | Status |
|---|---|---|---|
| S14 | Hossain, M. K., Aljoby, W. (2025). *NetIntent: Leveraging Large Language Models for End-to-End Intent-Based SDN Automation.* arXiv:2507.14398. | https://arxiv.org/abs/2507.14398 | **[A]** |
| S15 | Quansah, P. K., Bonnah, E. (2026). *NeuroNL2LTL: A Neurosymbolic Framework for Natural Language Translation of Linear Temporal Logic.* arXiv:2605.22874 (submitted 2026-05-20). | https://arxiv.org/abs/2605.22874 | **[A]** Recent preprint. |
| S16 | English, W. H., Walker, C., Simon, D., Jha, S. K., Ewetz, R. (2025). *Verifiable Natural Language to Linear Temporal Logic Translation: A Benchmark Dataset and Evaluation Suite.* arXiv:2507.00877. | https://arxiv.org/abs/2507.00877 | **[A]** |
| S17 | Sulír, M., Porubän, J. (2020). *Designing Voice-Controllable APIs.* arXiv:2012.00818. | https://arxiv.org/abs/2012.00818 | **[A]** |
| S18 | Van Brummelen, J., Weng, K., Lin, P., Yeo, C. (2020). *Convo: What does conversational programming need? An exploration of machine learning interface design.* arXiv:2003.01318. | https://arxiv.org/abs/2003.01318 | **[A]** |
| S19 | Havare, J., Tamilselvam, S., Mittal, A., Thorat, S., Jadia, S., Apte, V., et al. (2025). *CodeVaani: A Multilingual, Voice-Based Code Learning Assistant.* arXiv:2511.20654. | https://arxiv.org/abs/2511.20654 | **[A]** |

## F. Code-mixed Indic NLP and regional-language coding tools

| ID | Source | Link | Status |
|---|---|---|---|
| S20 | Srivastava, V., Singh, M. (2021). *HinGE: A Dataset for Generation and Evaluation of Code-Mixed Hinglish Text.* arXiv:2107.03760. | https://arxiv.org/abs/2107.03760 | **[A]** |
| S21 | Sheth, R., Beniwal, H., Singh, M. (2025). *COMI-LINGUA: Expert Annotated Large-Scale Dataset for Multitask NLP in Hindi-English Code-Mixing.* arXiv:2503.21670. | https://arxiv.org/abs/2503.21670 | **[A]** |
| S22 | Agarwal, A., Gupta, J., Goel, R., Upadhyay, S., Joshi, P., Aravamudhan, R. (2022). *CST5: Data Augmentation for Code-Switched Semantic Parsing.* arXiv:2211.07514. | https://arxiv.org/abs/2211.07514 | **[A]** |
| S23 | Vivek76760. *BhashaCode* (GitHub repository). | https://github.com/Vivek76760/BhashaCode | **[B]** HTTP 200; page description: "A multi-lingual system programming language engine allowing native coding in Hindi, Tamil, Telugu, and other Indian scripts simultaneously." Not executed or audited. |
| S24 | Wikipedia. *Hindawi Programming System.* | https://en.wikipedia.org/wiki/Hindawi_Programming_System | **[C]** HTTP 200; background only. |
| S31 | BhashaX — "Code in Your Mother Tongue" (landing page). | https://bhashax.org | **[C]** HTTP 200 with browser User-Agent on 2026-12-24 (an earlier default-UA curl returned 406); only the page title was reviewed. |
| S32 | GUVI (HCL GUVI) — learning platform. | https://www.guvi.in | **[B]** HTTP 200; meta description describes coding/data-science courses "in your native language". Education platform, not a rule-verification system. |

## G. Sarvam AI documentation (used for implementation)

| ID | Source | Link | Status |
|---|---|---|---|
| S25 | Sarvam AI Docs. *Chat Completions (v2).* | https://docs.sarvam.ai/api-reference/chat/chat-completions-v2 | **[S]** HTTP 200; docs content fetched 2026-12-24 and used for `POST /v2/chat/completions`, model IDs (`sarvam-105b`, `sarvam-105b-conversations`, …), `response_format` with `json_schema`. Live call never made. |
| S26 | Sarvam AI Docs. *Speech to Text — Transcribe.* | https://docs.sarvam.ai/api-reference/speech-to-text/transcribe | **[S]** HTTP 200; fetched 2026-12-24 and used for `POST /speech-to-text`, `saaras:v4`, `mode=codemix`, `language_code`. Live call never made. |
| S27 | Sarvam AI Docs. *Text to Speech — Convert.* | https://docs.sarvam.ai/api-reference/text-to-speech/convert | **[S]** HTTP 200; fetched 2026-12-24 and used for `POST /text-to-speech`, `bulbul:v4-flash`, speaker IDs, base64 `audios`. Live call never made. |
| S28 | Sarvam AI Docs. *Voice Agents — Introduction.* | https://docs.sarvam.ai/voice-agents/introduction | **[B]** HTTP 200. |
| S29 | Sarvam AI Docs. *Voice agent harness: context, tools and the agentic loop.* | https://docs.sarvam.ai/voice-agents/build/concepts/harness | **[B]** HTTP 200; listed in the `voice-agents/llms.txt` index (fetched 2026-12-24); page content not read in full. |
| S30 | Sarvam AI Docs. *llms.txt* index. | https://docs.sarvam.ai/llms.txt | **[S]** HTTP 200; used to discover API/voice-agent pages and auth guidance (e.g. `api-subscription-key` header, `SARVAM_API_KEY` env var). |

## H. Indian voice-agent platforms and builders (landing pages reviewed)

| ID | Source | Link | Status / description |
|---|---|---|---|
| S33 | Bolna | https://www.bolna.ai | **[B]** HTTP 200. Title/description: AI voice agent platform for India; natural phone conversations in Hindi, English, Tamil and more; pay per minute. |
| S34 | SquadStack | https://www.squadstack.com | **[B]** HTTP 200. Title: "Voice AI Agents for Sales in India \| 9 Indian Languages \| SquadStack.ai". |
| S35 | Ringg AI | https://www.ringg.ai | **[B]** HTTP 200. Title/description: AI voice and chat agent platform; multilingual agents for calls, chat, WhatsApp, web. |
| S36 | Vomyra | https://vomyra.com | **[B]** HTTP 200. Title/description: AI voice agents with Indian phone numbers; no-code platform. |

`https://www.thinnest.ai` returned no HTTP response (`curl` code 000, timeout) on 2026-12-24 and is therefore **not** used as a source. Landing pages above were reviewed only for high-level positioning; no product demo or documentation audit was performed. Statements such as "no public documentation of formal conflict verification found" describe what we saw, not proof of absence.

---

## Notes on access and verification

- **arXiv API:** `https://export.arxiv.org/api/query?id_list=…&max_results=30` returned Atom XML with titles, authors, submission dates and abstracts for all 17 arXiv IDs on 2026-12-24. Individual `https://arxiv.org/abs/<id>` pages all returned HTTP 200 on the same date.
- **HTTP status checks:** performed with browser-like `User-Agent` headers via `curl -L` (25 s timeout per URL).
- **Status codes observed:** 200 for all listed sources except DOI `10.1162/COLI_a_00168` (403) and `thinnest.ai` (000, excluded). BhashaX returned 406 with a non-browser default and 200 with a browser User-Agent.
- **Not verified:** peer-review status/venues for arXiv preprints; full-text claims beyond abstracts; product capabilities beyond landing pages/documentation; any live Sarvam API behavior.
- **Missing source types:** patent databases, IEEE Xplore/ACM DL full text, regional-language press, product demo videos, pricing pages, offline/private deployments. See [README.md](README.md) for how this bounds the novelty claim.
