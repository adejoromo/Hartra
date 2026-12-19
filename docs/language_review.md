# Yoruba and Hausa review list (native-speaker review needed)

Status: **draft, not reviewed.** The Yoruba (`i18n/yo.json`) and Hausa (`i18n/ha.json`) strings
were written by the assistant as working drafts. They must be checked by a native speaker before
anyone treats them as final. The app shows a "draft translation" notice whenever Yoruba or Hausa
is selected.

What is never translated: numbers, naira amounts, dates, rule numbers, official names (Nigeria
Revenue Service, Kwara State Internal Revenue Service, Nigeria Tax Administration Act), and rule
citations. The agent keeps these exactly as the tools return them.

## Key tax terms to review (the first 20 matter most)

| # | English term | Yoruba draft | Hausa draft | Notes for the reviewer |
|---|---|---|---|---|
| 1 | tax | owó-orí | haraji | |
| 2 | turnover | owó tí wọ́n gbà | kuɗin da aka samu | Total sales over a period. Check this is not read as profit. |
| 3 | small business | iṣẹ́ kékeré | ƙaramin kasuwanci | Legal term in the Act: "Small Business". |
| 4 | fixed assets | àwọn ohun ìní tí kò ṣeé gbé | kadarori marasa motsi | Ovens, mixer, display units. |
| 5 | threshold | ààlà | iyaka | The limit that decides small-business status. |
| 6 | expense | ìnáwó | kashe-kashe | |
| 7 | net position (not tax) | ipò ìkẹyìn | matsayin riba | Must not sound like a tax amount. |
| 8 | receipt | ìwé ẹ̀rí ìsanwó | rasit | |
| 9 | records / books of account | àkọsílẹ̀ | rikodi | The Act's duty to keep books. |
| 10 | supplier payment | ìsanwó olùpèsè | biyan mai kawo kaya | |
| 11 | tax office | ọ́fíìsì owó-orí | ofishin haraji | Used in "confirm with the tax office". |
| 12 | confirm with the tax office | jẹ́rìísí pẹ̀lú ọ́fíìsì owó-orí | tabbatar da ofishin haraji | The most important phrase. It must read as "check", not "approved". |
| 13 | guidance only, not tax advice | ìtọ́sọ́nà nìkan ni, kìí ṣe ìmọ̀ràn owó-orí | jagora ne kawai, ba shawarar haraji ba | Pitch limit. Must be clear. |
| 14 | approval | ìfọwọ́sí | amincewa | The owner's approval button. |
| 15 | draft (message) | ìwé àkọ́kọ́ | daftari | Not sent. |
| 16 | audit / auditor | olùṣàyẹ̀wò | mai bincike | |
| 17 | VAT | (not translated in the UI) | (not translated in the UI) | Reviewer: advise whether to keep "VAT" or use a local term. |
| 18 | annual return | (not in the UI yet) | (not in the UI yet) | Add if the demo needs it. |
| 19 | penalty | (not in the UI yet) | (not in the UI yet) | Add if the demo needs it. |
| 20 | tax identification number | (not in the UI yet) | (not in the UI yet) | Add if the demo needs it. |

Reviewer: please mark each row correct, wrong (with the fix), or unsure, and note any dialect
choice (for example standard Yoruba versus a regional form, and Hausa orthography for hooked
letters).
