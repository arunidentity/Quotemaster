# Management demonstration checklist - 2 January 2027
Rehearse the whole list on the demo laptop at least once before the day, with **synthetic or approved-to-show data only**.

Before: [ ] install `QuoteMaster_Setup_2.5.0_x64.exe`; compare the SHA-256 with SHA256SUMS.txt [ ] backup of the current working installation taken [ ] Word and a PDF reader installed [ ] screen scaling 100 %/125 %/150 % checked [ ] airplane mode on (proves offline operation) [ ] logins ready: Administrator, Manager, Coordinator, Sales Engineer.

Story (about 15 min):
1. Administrator creates a Sales Engineer; shows roles. 
2. Sales Engineer imports an RFQ, picks the customer, prepares the quotation, submits. Show: cannot release.
3. Coordinator exports a file for the Manager (offline route) - optional.
4. Manager opens Approvals: pending list, preview, margin and exception flags. Return one quotation with a comment; show the preparer sees it.
5. Select several, Approve selected: show red blocked, amber acknowledgement, numbers issued in sequence.
6. Open the Word/PDF: number `MIQS…/yy/initials`, navy total, footer, DRAFT label absent.
7. Edit an approved quotation: approval withdrawn, revision 2, same number.
8. Audit history and numbering audit.
9. Archive search across thousands of quotations; Opportunity Radar to draft (no prices invented).
10. Close, reopen: login, data intact.
Fallbacks: if Word is missing show the PDF; if login fails use the Administrator recovery described in INSTALL_GUIDE; keep the backup of the demo database.
