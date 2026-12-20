# Pitch evidence

## Published figures

- [PIB programme summary](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2304549) reports over 92.46 crore insured applications since Kharif 2016 through Rabi 2025–26. More than 26.33 crore applications received payments totalling over ₹2.06 lakh crore. Applications can repeat across seasons.
- [PIB Kharif update](https://www.pib.gov.in/PressNoteDetails.aspx?ModuleId=3&NoteId=159760&lang=1&reg=3) reports 241.38 lakh farmers insured by 27 August 2026.
- [Lok Sabha question 125, 29 July 2025](https://sansad.in/getFile/lsapps/loksabhaquestions/annex/185/AS125_opgcdx.pdf?source=lsapps#page=2) reports ₹5,405.2 crore pending (5.9%) for 2020–21 through Kharif 2024. Reasons include delayed state contributions, bank submissions and yield disputes. Do not attribute the total to officer delay.
- [PIB 2024–25 application breakdown, page 3](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/aug/doc2025811604501.pdf#page=3) gives loanee 48%, marginal 17.6% and tenant 6.5%. Categories may overlap.
- [SBI General process](https://www.sbigeneral.in/claimprocess) describes a 72-hour incident reporting window for localised and post-harvest loss, including helpline 14447, bank, agriculture department and crop app channels. Surveyor appointment is within 48 hours of reporting. The prototype approximates the incident using midnight IST.
- [PIB technology brief](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2026/feb/doc2026214789901.pdf) states that Kisan e-Mitra exceeded 93 lakh queries by December 2025 and serves 11 languages. [PIB on CLAP](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2289028&lang=2&reg=48) describes digital assessment of localised crop damage.

## DEMO measurements

[Sarvam 105B extraction](results/extraction.json) matched 145 of 150 fields (96.67%) on 30 synthetic typed messages across English, Hindi and Telugu. All 30 returned valid records. Crop, damage type, date and acreage each matched 30/30. Village matched 25/30 (83.33%). Five outputs spelled Rampur as Ramapur. The benchmark used one village and three crops. We tuned the prompt on this set, so this measures the development examples only. Speech and accuracy on unseen villages remain unmeasured.

The previous model and prompt scored 77.33% overall, 53.33% on crop and 33.33% on village. An initial Sarvam prompt scored 88% before adding multilingual crop and damage vocabulary. The final run exceeded the 85% typed target. The provider, prompt and crop normalization changed together. The benchmark scores extracted fields before the registry lookup that runs when saving a claim.

[Injected errors](results/fraud.json) triggered 16 of 20 bad cases and zero of 20 good cases. Four displaced single-photo cases escaped the spread rule. Predictions and photo metadata were synthetic. This does not measure field fraud detection.

[Pipeline](results/pipeline.json) starts with 60 synthetic claims. Of these, 44 reached MAO review, 31 reached verification and 21 reached insurer review. Recorded completed stages have a constructed two-hour median. Human timing data remain uncollected. [Protocol](../eval/timing_protocol.md).

[Model correction](MODEL_CORRECTION.md) explains the two checkpoints. The shipped weights match the root metrics (12/12). The backend metrics describe a different checkpoint (10/12). Each report lists 39 training photos. This is a tiny hold-out, not field accuracy.
