# QuoteMaster 2.5.0 - operating manual

## 1. First start
* A fresh installation asks you to create the **Administrator** (name, user name, password of at least 8 characters). After that every start asks for a user name and password.
* An upgraded installation keeps all quotations, customers and numbers. Until the first user exists it behaves exactly like 2.4.x (no login).

## 2. Roles
| Role | Can |
|---|---|
| Coordinator, Sales Engineer | prepare quotations, **Submit for approval**, see their own returned quotations |
| Manager | everything above, plus Approvals: preview, approve, return, audit history; release (issue the MIQS number) |
| Administrator | everything above, plus Users, pairing files, settings, "manager may approve own quotation" switch |
Five wrong passwords lock a user for 10 minutes. Passwords are never stored in readable form. Change your own password in the user menu.

## 3. Preparing and submitting (Coordinator / Sales Engineer)
1. Build the quotation as usual (RFQ import, Customer Master, Quotation Library).
2. **Generate and Save > Submit for approval.** Problems that block approval (red) are listed first. The quotation shows "Submitted"; editing it withdraws the submission.
3. If you work on a different computer from the Manager: **Save file for the Manager** (a small signed `.qmpkg`), send it by e-mail or USB. When the Manager returns a decision file, load it in **Settings > Import decision file**.

## 4. Approving (Manager)
1. Open **Approvals**. If you work on a second computer, first use **Import submissions** and pick the folder of `.qmpkg` files.
2. The list shows customer, prepared by, submitted date, value, margin and any exceptions. **Preview** shows the quotation exactly as it will be sent.
3. Tick several rows and press **Approve selected**. Each quotation is checked again; red items are never approved; amber items need the acknowledgement box (recorded). Numbers are issued in one step, each exactly once.
4. **Return** needs a correction comment; the preparer sees it. **History** shows who did what and when.
5. A quotation edited after approval loses its approval, gets the next revision with the **same number**, and needs approving again.
The first approval on a new installation asks for the last MIQS number already used so numbering continues without a gap.

## 5. Quotation documents
Word, PDF and Excel are produced together. The document number reads `MIQS<no>/<yy>/<preparer initials>`. Opening sentence, validity, delivery, payment (30 days by default) and optional rows (warranty, supplier, freight, origin) come from the quotation. More details has **First column heading** (RFQ NO. or ITEM) and **Totals** (summary, or vat_note for price-list quotes). Unreleased quotations are marked DRAFT on every page.

## 6. Archive
**Saved quotations** searches 10,000+ quotations (customer, number, catalogue number, date, status). 500 rows are shown; press **Show more**. Re-exporting a released quotation keeps its number and revision.

## 7. Backup and recovery
Settings > Backup writes a restorable copy of the database. After a crash during export the program finishes the interrupted export on the next start with the same number. See `BACKUP_RECOVERY.md`.

## 8. If something looks wrong
Do not edit the database. Use Settings > Numbering audit to check the number chain, and send the aggregated error text (no customer data) to support.
