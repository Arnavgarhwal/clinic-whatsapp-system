# DPDP gap review

Reviewed 30 December 2026 against the Digital Personal Data Protection Act, 2023 and the DPDP Rules, 2025.
This is a technical review by an AI assistant, **not legal advice**. Have a lawyer check it, and the Hindi and Marathi notices, before relying on it.

The duties on businesses (Rules 3 and 5 to 16) start on **13 May 2027**. A proposal to bring this forward had not been notified in the sources checked. Penalties for weak security can reach Rs 250 crore.

## Handled in the software
| Requirement | How |
|---|---|
| Notice in clear language, including Indian languages (s.5, Rule 3) | Consent message and public `/privacy` page in English, Hindi and Marathi |
| Consent by a clear action, and withdrawal just as easy (s.6) | "I agree" button; "My data & privacy" then "Withdraw consent" stops clinic-started messages at once |
| No clinic-started messages without consent | Checked before every reminder, confirmation and offer. Staff-added patients need "Agreed to messages" |
| Patients under 18 (s.9) | Guardian is asked to confirm. Healthcare providers have a limited exemption (Fourth Schedule), only for the child's health services |
| Access, correction, erasure, complaint (s.11 to 13), answered within 90 days (Rule 14) | Requests from WhatsApp appear under Privacy with a due date; data copy and erase are on the patient page |
| Keep data and processing logs at least one year (Rule 8(3)) | Erasure removes identity from daily use and seals a copy for one year. Chats are kept at least 12 months |
| Access control, access records, encryption, backups (Rule 6) | Roles, audit table, HTTPS, hashed passwords, encrypted daily backups |

## Still open: for the clinic to do
1. **Fill in the privacy contact** in Settings (Rule 9). The default is only a placeholder.
2. **Accept data processing terms** with Meta, Vercel and Supabase (s.8(2)). Vercel's free plan is not for business use.
3. **Name who handles a breach** and read [BREACH.md](BREACH.md).
4. **Ask your medical council or lawyer how long clinical records must be kept.** Visit notes and bills are not deleted automatically.
5. **Verify identity** before handing over a data copy or erasing. Nomination requests (s.14) arrive as complaints and are handled by hand.
6. For walk-in children, get the guardian's consent in person.

## Still open: technical
- **Logs for one year:** the app's audit table is kept, but Vercel and Supabase platform logs are short-lived on free plans. Use a paid plan or a log drain.
- No two-step sign-in for staff.
- Nobody is alerted automatically about suspicious access; review the audit table and failed sign-ins.
- Backups are only off-site if email is set up or someone downloads them. A backup also holds data erased after it was taken, for up to 14 daily backups.
- Meta handles WhatsApp messages and may process them outside India. The database and app run in Mumbai.
