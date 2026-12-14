# QuoteMaster 2.5.0 - shared approval architecture

## Principle
One computer, the **authority** (normally the Manager's), owns MIQS numbering and approval. Everyone else prepares quotations offline on their own computer and sends them as small signed files. Nothing needs a server, a network connection or the internet.

```
 preparer (offline)                         authority computer
 ------------------                         ------------------
 prepare quotation                          Approvals > Import submissions
 Generate and Save > Save file for the  --> (folder, e-mail attachment or USB)
 Manager  (.qmpkg, signed)                  Manager previews, approves several at once
                                            -> MIQS numbers issued here only, atomically
 Settings > Import decision file        <-- decision .qmpkg (approved + number / returned + comment)
```
On a single computer (one Manager who also prepares) nothing changes: Submit, then approve in the same program.

## MIQS uniqueness
* A number is issued only inside the authority's release transaction (`BEGIN IMMEDIATE`): number + approval + FINAL + "export pending" commit together or not at all.
* The append-only, hash-chained `numbering_ledger` binds each number to exactly one quotation; database unique indexes make a duplicate impossible even if code is wrong.
* A preparer's computer never issues numbers. A number typed into an offline quotation is stripped on import. A decision package carries the authority's number back; the preparer's copy records it as "adopted".
* Two preparers, bulk approval of any size, or two windows on one database all produce unique, sequential numbers (tested with six concurrent processes).

## Authenticity and secrecy
* Each user has a private exchange key. The Administrator creates a **pairing file** (Users > Pairing file) for one user; loading it in Settings lets that computer sign packages. Packages are HMAC-SHA256 signed over manifest and content.
* Refused and logged: unknown installation, unknown or disabled sender, wrong key, altered file, content that does not match its description.
* The pairing file is a secret (like a password). A shared symmetric key means a paired computer can only act as the user it was issued to; it is not a public-key system. Revoke by disabling the user or by issuing a new key (administrator action; see limitations).

## Conflicts (nothing is overwritten silently)
| Situation on the authority | Result |
|---|---|
| Same package again | harmless duplicate |
| Same content already waiting | duplicate |
| Waiting, same sender sends an edited version | newer replaces it; the older is archived in the revision history |
| Waiting, a different colleague sends a different version | refused as a conflict; the two must reconcile |
| Already approved (MIQS issued), sender re-sends the same or lower revision | refused as stale (explains the number) |
| Already approved, sender sends a higher revision (edited copy of the released one) | accepted as a new revision; the number is kept; approval starts again |
| Draft / returned | replaced; older archived |

## Edits and approvals
* A submitted quotation is frozen by content hash. Any material edit before approval withdraws the submission; any edit after approval invalidates the approval, raises the revision, keeps the number, and the quotation must be approved again.
* Bulk approval re-runs every gate per quotation. Red (mandatory) findings are never approved in bulk. Amber exceptions are approved only when the Manager ticks the acknowledgement; each acknowledged exception is written to the audit log. A Manager cannot approve a quotation he or she submitted unless an Administrator allows it.

## Roles
| Role | Prepare / submit | Approve / return / release | Dashboard & audit | Users, pairing, settings |
|---|---|---|---|---|
| Coordinator | yes | no | no | no |
| Sales Engineer | yes | no | no | no |
| Manager | yes | yes | yes | no |
| Administrator | yes | yes | yes | yes |
Permissions are enforced in the engine on every protected call and re-read from the database (a demoted or disabled user loses rights at once).

## Audit
Append-only, hash-chained logs: `numbering_ledger` (every number event, including refusals) and `activity_log` (sign-ins, user changes, submissions, approvals, returns, package exchange). Both can be verified end to end.

## Known limitations (also in the defect register)
* Pairing keys are symmetric; there is no automatic key rotation or revocation list.
* The authority computer is a single point of approval; if it is lost, restore from backup (Settings > Backup).
* Packages are files: they have no live notification. The Manager imports, the preparer imports the decision.
* Conflicting edits are detected and refused, not merged.
