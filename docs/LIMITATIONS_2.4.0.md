# QuoteMaster 2.4.0: limitations and missing inputs

**Not yet validated on the owner's PC.** Automated checks ran on GitHub-hosted Windows and Linux with synthetic data. The real-data checks listed in the build report were run privately on a development machine and are not part of the repository.

## Limits of the software
- Invoice lines carry **no catalogue number**. Historical prices reach a catalogue number only after you **approve a link** (Sales history window) or when the wording is an unapproved *suggestion* (shown, never used for a price). Expect most price suggestions to need that first approval.
- The stock reports have **no manufacturer column**. Manufacturer is blank unless a price list or a later report supplies it, so brand rules (for example VWR UK catalogue conventions) can only act on the brand written in the RFQ.
- Physical closing quantity is **not** available-to-promise (reserved / allocated stock is not in any file).
- Book value is **not** landed cost. Gross profit is shown only against a verified landed cost; none is loaded yet.
- A price list is list / net evidence in its own currency. No currency conversion is assumed; foreign-currency or older-than-12-months lists are flagged.
- Customer activation is protected by an automatic backup and an audit entry, but it is not a one-click batch rollback; restore the backup (Backup and data) to undo it. Imports of other file types can be rolled back per batch.
- Possible duplicate customers (many branches share one TRN) are queued, not merged: reviewing them is a manual job.
- Churned-customer and dropped-item workbooks are derived views and are not imported as transactions; the same analyses are computed from invoice history instead.
- The installer is not code-signed.

## Data still needed (nothing here has been invented)
Purchase register / supplier invoices; verified landed costs; reserved / allocated stock; regular updated stock snapshots; supplier master; manufacturer price lists (reusable import is ready); historical quotation files; customer-specific price agreements.
