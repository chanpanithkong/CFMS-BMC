# Café POS / Food & Beverage POS (FBPOS) | Software Requirements Specification

**ICTBMC-FBPOS-SRS-2026-001**

ICT BMC · Cambodia · Version 1.0 · 12 December 2026 · Draft for stakeholder review

[Table of contents](#4-table-of-contents)

## 2. Document Control


### 2.1 Ownership and intended use

ICT BMC Enterprise Software Engineering Division maintains this proposed baseline for cafés, beverage shops and restaurants in Cambodia. Owners, cashiers, servers, baristas, cooks, inventory staff and implementation teams can use the same order examples to review expected behavior.

### 2.2 Approval register


| Decision owner | Responsibility | Status |
|---|---|---|
| Business owner | Channels, rollout, commercial rules and acceptance | Pending |
| Outlet manager | Register discipline, table service, changes and handoff | Pending |
| Kitchen and beverage leads | Recipe yields, modifiers, routing, waste and fallback operation | Pending |
| Finance lead and local adviser | Taxes, service charges, currency, payment and reporting treatment | Pending |
| Technology and privacy leads | Integration contracts, access, resilience and retention | Pending |

### 2.3 Change control

For each proposed change, record the affected requirement IDs, menu or recipe revision, impact on open checks, expected financial effect and acceptance tests. Keep the approval record with the subsequent release baseline.

### 2.4 Document identity

ICTBMC-FBPOS-SRS-2026-001. Initial version 1.0 issued 12 December 2026 for stakeholder review.

## 3. Revision History


| Version | Date | Change | Status |
|---|---|---|---|
| 1.0 | 12 December 2026 | Initial café and restaurant requirements, examples and verification plan | Draft |

## 4. Table of Contents

- [2. Document Control](#2-document-control)
- [3. Revision History](#3-revision-history)
- [5. Introduction](#5-introduction)
- [6. Overall Description](#6-overall-description)
- [7. Functional Requirements](#7-functional-requirements)
- [8. Business Rules](#8-business-rules)
- [9. Non-Functional Requirements](#9-non-functional-requirements)
- [10. Database Design](#10-database-design)
- [11. Entity Relationship Diagram (ERD)](#11-entity-relationship-diagram-erd)
- [12. System Architecture](#12-system-architecture)
- [13. System Workflows](#13-system-workflows)
- [14. User Interface Requirements](#14-user-interface-requirements)
- [15. API Specifications](#15-api-specifications)
- [16. Role and Permission Matrix](#16-role-and-permission-matrix)
- [17. Data Validation Rules](#17-data-validation-rules)
- [18. Error Handling](#18-error-handling)
- [19. Security Requirements](#19-security-requirements)
- [20. Reporting Requirements](#20-reporting-requirements)
- [21. Integration Requirements](#21-integration-requirements)
- [22. Acceptance Criteria](#22-acceptance-criteria)
- [23. Test Scenarios (Given-When-Then)](#23-test-scenarios-given-when-then)
- [24. Project Scope and Implementation Phases](#24-project-scope-and-implementation-phases)
- [25. Risks and Mitigation](#25-risks-and-mitigation)
- [26. Appendices](#26-appendices)
  - [Appendix A. Docker Compose Deployment Blueprint](#appendix-a-docker-compose-deployment-blueprint)
  - [Appendix B. Requirements Traceability Matrix](#appendix-b-requirements-traceability-matrix)
  - [Appendix C. Database Data Dictionary Catalogue](#appendix-c-database-data-dictionary-catalogue)
  - [Appendix D. API Endpoint Inventory](#appendix-d-api-endpoint-inventory)
  - [Appendix E. UI Screen Inventory and Navigation Map](#appendix-e-ui-screen-inventory-and-navigation-map)
  - [Appendix F. Accounting Export and Control Accounts](#appendix-f-accounting-export-and-control-accounts)
  - [Appendix G. Document Numbering Conventions](#appendix-g-document-numbering-conventions)
  - [Appendix H. Business Document Status Transitions](#appendix-h-business-document-status-transitions)
  - [Appendix I. Sample Business Data and Transaction Scenarios](#appendix-i-sample-business-data-and-transaction-scenarios)
  - [Appendix J. Environment Variable and Configuration Specifications](#appendix-j-environment-variable-and-configuration-specifications)
  - [Appendix K. Business Document Templates](#appendix-k-business-document-templates)
  - [Appendix L. Data Migration and Reconciliation Plan](#appendix-l-data-migration-and-reconciliation-plan)
  - [Appendix M. Outstanding Stakeholder Decisions and Assumptions](#appendix-m-outstanding-stakeholder-decisions-and-assumptions)
  - [Appendix N. Requirements Coverage Summary and Quality Control Report](#appendix-n-requirements-coverage-summary-and-quality-control-report)
  - [Appendix O. Mermaid Diagram Source](#appendix-o-mermaid-diagram-source)



## 5. Introduction


### 5.1 Purpose

One guest purchase may produce a food ticket, a bar ticket, several payments and multiple ingredient movements. This specification explains which event creates each record and how staff can correct it without losing the history of the meal or charging the guest twice.

### 5.2 Scope

The proposed release serves single and multi-outlet operators with counter sales, dine-in rounds, takeaway, assisted pickup and delivery. It covers food and drink modifiers, timed offers, production displays, kitchen printers, ingredient purchasing, batch yields, stock counts, loyalty, payment settlement and accounting export. A partner adapter supports externally placed orders. A consumer delivery marketplace, payroll, route optimization, full accounting and direct guest self-ordering require separate scope decisions.

### 5.3 Terms used by staff


| Term | Meaning |
|---|---|
| Order | The guest request and its revision history across service rounds. |
| Check | The financial allocation of some or all ordered quantities. A check may have multiple tenders. |
| Station ticket | Work assigned to one destination for a specific send revision, such as Bar or Kitchen. |
| Fire | Release approved order lines to their assigned preparation station. |
| KDS | Kitchen display system used at the bar, hot kitchen or expediting counter. |
| Recipe issue | Signed stock movement for the ingredients used in one actual preparation. |
| Comp | An authorized complimentary charge adjustment that retains the production record. |
| Trading date | Outlet reporting date determined by the local cutoff, independently of calendar midnight. |

### 5.4 Reference basis

The ICT BMC structure uses ISO/IEC/IEEE 29148:2018 as a requirements-engineering reference. This draft uses fictional prices and transaction examples. Production policies require the approvals listed in Appendix M.

## 6. Overall Description


### 6.1 Product perspective

An outlet operates a register and service tablets against the same order record. The bar and kitchen work independently. The expediter combines station results at pickup. Finance checks the tender ledger against receipts, while the stock controller can trace a deduction to a specific item, preparation attempt and lot.

[View diagram — System context of the Café POS / Food & Beverage POS](#ocontext--system-context-of-the-café-pos--food--beverage-pos)


### 6.2 Product Functions Summary


The FBPOS consists of 16 modules. The dependency column lists modules whose services or data the module requires; the phase column refers to Section 24.

| Module ID | Module Name | Required Capabilities | Depends on | Phase | Type | FRs |
|---|---|---|---|---|---|---|
| M01 | Outlet administration | outlets, terminals, users, grants | Merchant provisioning | 1 | Core | 8 |
| M02 | Menu and modifiers | menu items, variants, modifier groups, options | IAM and outlet scope | 1 | Core | 10 |
| M03 | Prices, deals and charges | price books, offers, charges, overrides | IAM and outlet scope | 1 | Core | 8 |
| M04 | Tables and guest service | areas, dining tables, table sessions, seat allocations | IAM and outlet scope | 2 | Core | 8 |
| M05 | Order entry and fulfillment | orders, order lines, line options, handoffs | IAM and outlet scope | 2 | Core | 10 |
| M06 | Kitchen and barista display | stations, tickets, ticket items, remakes | IAM and outlet scope | 2 | Core | 10 |
| M07 | Checks, splitting and receipts | checks, check lines, splits, receipts | IAM and outlet scope | 2 | Core | 10 |
| M08 | Payments and refunds | tenders, payment events, refunds, fx rates | IAM and outlet scope | 2 | Core | 8 |
| M09 | Recipes and batch preparation | recipes, components, prep batches, usage events | IAM and outlet scope | 1 | Core | 8 |
| M10 | Ingredients and outlet stock | ingredients, lots, movements, locations | IAM and outlet scope | 2 | Core | 8 |
| M11 | Purchasing and branch transfers | suppliers, purchase orders, goods receipts, transfers | IAM and outlet scope | 3 | Core | 8 |
| M12 | Waste and stock counts | waste, counts, count lines, adjustments | IAM and outlet scope | 3 | Core | 8 |
| M13 | Customers and loyalty | customers, loyalty rules, point events, consents | IAM and outlet scope | 3 | Core | 8 |
| M14 | Pickup and delivery | channel orders, pickup queue, dispatches, partner settlements | IAM and outlet scope | 3 | Core | 8 |
| M15 | Shift close and accounting | shifts, cash entries, closings, journals | IAM and outlet scope | 2 | Core | 8 |
| M16 | Reporting and audit | report runs, audit events, imports, device jobs | IAM and outlet scope | 4 | Core | 8 |


[View diagram — Module dependency map](#omodules--module-dependency-map)


### 6.3 User classes


| Role code | User class (role) | Characteristics and typical use | Main modules |
|---|---|---|---|
| ADM | Administrator | Assigned duties in outlet administration. | IAM |
| MENU | Menu manager | Assigned duties in menu and modifiers, prices, deals and charges. | MNU, PRC |
| WAIT | Server | Assigned duties in tables and guest service, pickup and delivery, menu and modifiers, order entry and fulfillment, checks, splitting and receipts, kitchen and barista display. | MNU, FLR, ORD, KDS, BIL, DLV |
| CASH | Cashier | Assigned duties in order entry and fulfillment, checks, splitting and receipts, menu and modifiers, tables and guest service, kitchen and barista display, payments and refunds, shift close and accounting, customers and loyalty, pickup and delivery, reporting and audit. | MNU, FLR, ORD, KDS, BIL, PAY, CRM, DLV, FIN, RPT |
| COOK | Station operator | Assigned duties in kitchen and barista display, order entry and fulfillment, recipes and batch preparation, waste and stock counts. | ORD, KDS, REC, CNT |
| FIN | Finance officer | Assigned duties in payments and refunds, shift close and accounting, checks, splitting and receipts, reporting and audit, pickup and delivery. | BIL, PAY, DLV, FIN, RPT |
| CHEF | Recipe manager | Assigned duties in recipes and batch preparation, menu and modifiers, ingredients and outlet stock, waste and stock counts, kitchen and barista display. | MNU, KDS, REC, INV, CNT |
| STOCK | Stock controller | Assigned duties in ingredients and outlet stock, waste and stock counts, purchasing and branch transfers, recipes and batch preparation. | REC, INV, PUR, CNT |
| BUY | Purchasing officer | Assigned duties in purchasing and branch transfers, ingredients and outlet stock. | INV, PUR |
| LEAD | Outlet supervisor | Assigned duties in customers and loyalty, prices, deals and charges, order entry and fulfillment, checks, splitting and receipts, payments and refunds, shift close and accounting, waste and stock counts, kitchen and barista display, purchasing and branch transfers, reporting and audit. | PRC, ORD, KDS, BIL, PAY, PUR, CNT, CRM, FIN, RPT |
| AUD | Business auditor | Assigned duties in reporting and audit, checks, splitting and receipts, shift close and accounting, ingredients and outlet stock, payments and refunds, kitchen and barista display. | KDS, BIL, PAY, INV, FIN, RPT |
| SYS | Service worker | Assigned duties in outlet administration, menu and modifiers, prices, deals and charges, tables and guest service, order entry and fulfillment, kitchen and barista display, checks, splitting and receipts, payments and refunds, recipes and batch preparation, ingredients and outlet stock, purchasing and branch transfers, waste and stock counts, customers and loyalty, pickup and delivery, shift close and accounting, reporting and audit. | IAM, MNU, PRC, FLR, ORD, KDS, BIL, PAY, REC, INV, PUR, CNT, CRM, DLV, FIN, RPT |

 

### 6.4 Operating environment

Counter and table-service browsers connect to a cloud service or a local outlet server. Approved printers and cash drawers connect through paired adapters. The outlet can select screen-based preparation, paper routing or a controlled fallback from one to the other.

### 6.5 Constraints

The baseline requires an authoritative server connection for final posting. A lost connection preserves a visibly unsubmitted draft and queues no unverified card or QR collection. A local installation can continue local operations while the LAN server is reachable, subject to each external provider's availability. The outage procedure uses numbered manual slips with supervisor reconciliation.

### 6.6 Assumptions

An outlet supplies station assignments, supported printer profiles, effective menu prices, ingredient units, measured recipe yields, cash limits and responsibility for end-of-day reconciliation. Each outlet selects its permitted channels and prepay or postpay policy.

## 7. Functional Requirements


The baseline covers core capabilities and the configured channels. Section 22 identifies the measurable result for each requirement. Module permissions are further constrained by shift, outlet, station and activity in Section 16.

### 7.0 Requirement Summary by Module


| Module | Mandatory (M) | Optional (O) | Total | FR range |
|---|---|---|---|---|
| M01 Outlet administration | 8 | 0 | 8 | FR-001 – FR-008 |
| M02 Menu and modifiers | 10 | 0 | 10 | FR-009 – FR-018 |
| M03 Prices, deals and charges | 8 | 0 | 8 | FR-019 – FR-026 |
| M04 Tables and guest service | 8 | 0 | 8 | FR-027 – FR-034 |
| M05 Order entry and fulfillment | 10 | 0 | 10 | FR-035 – FR-044 |
| M06 Kitchen and barista display | 10 | 0 | 10 | FR-045 – FR-054 |
| M07 Checks, splitting and receipts | 10 | 0 | 10 | FR-055 – FR-064 |
| M08 Payments and refunds | 8 | 0 | 8 | FR-065 – FR-072 |
| M09 Recipes and batch preparation | 8 | 0 | 8 | FR-073 – FR-080 |
| M10 Ingredients and outlet stock | 8 | 0 | 8 | FR-081 – FR-088 |
| M11 Purchasing and branch transfers | 8 | 0 | 8 | FR-089 – FR-096 |
| M12 Waste and stock counts | 8 | 0 | 8 | FR-097 – FR-104 |
| M13 Customers and loyalty | 8 | 0 | 8 | FR-105 – FR-112 |
| M14 Pickup and delivery | 8 | 0 | 8 | FR-113 – FR-120 |
| M15 Shift close and accounting | 8 | 0 | 8 | FR-121 – FR-128 |
| M16 Reporting and audit | 8 | 0 | 8 | FR-129 – FR-136 |
| Total | 136 | 0 | 136 |  |


### 7.1 M01 Outlet administration


*Capabilities:* outlets, terminals, users, grants. *Depends on:* Merchant provisioning.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-001 | M | Assign each outlet its own trading-day cutoff and time zone | The system shall assign each outlet its own trading-day cutoff and time zone. **Acceptance:** AC-001 (Section 22). **Trace:** Rules: BR-IAM-01; Tables: outlets; API: API-IAM-005; UI: UI-IAM-01 |
| FR-002 | M | Protect the historical outlet identity on receipts | The system shall protect the historical outlet identity on receipts. **Acceptance:** AC-002 (Section 22). **Trace:** Rules: BR-IAM-01; Tables: outlets; API: API-IAM-003; UI: UI-IAM-01 |
| FR-003 | M | Pair a register to one approved outlet | The system shall pair a register to one approved outlet. **Acceptance:** AC-003 (Section 22). **Trace:** Rules: BR-IAM-02; Tables: terminals; API: API-IAM-011; UI: UI-IAM-02 |
| FR-004 | M | Invalidate a retired terminal's active access | The system shall invalidate a retired terminal's active access. **Acceptance:** AC-004 (Section 22). **Trace:** Rules: BR-IAM-02; Tables: terminals; API: API-IAM-012; UI: UI-IAM-02 |
| FR-005 | M | Disable active staff sessions after account suspension | The system shall disable active staff sessions after account suspension. **Acceptance:** AC-005 (Section 22). **Trace:** Tables: users; API: API-IAM-018; UI: UI-IAM-03 |
| FR-006 | M | Require a second factor for administrative work | The system shall require a second factor for administrative work. **Acceptance:** AC-006 (Section 22). **Trace:** Tables: users; API: API-IAM-016; UI: UI-IAM-03 |
| FR-007 | M | Restrict staff duties by active outlet and role | The system shall restrict staff duties by active outlet and role. **Acceptance:** AC-007 (Section 22). **Trace:** Tables: grants; API: API-IAM-024; UI: UI-IAM-04 |
| FR-008 | M | Expire temporary cover at the configured instant | The system shall expire temporary cover at the configured instant. **Acceptance:** AC-008 (Section 22). **Trace:** Tables: grants; API: API-IAM-025; UI: UI-IAM-04 |


### 7.2 M02 Menu and modifiers


*Capabilities:* menu items, variants, modifier groups, options. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-009 | M | Publish bilingual menu names and a preparation destination | The system shall publish bilingual menu names and a preparation destination. **Acceptance:** AC-009 (Section 22). **Trace:** Rules: BR-MNU-01; Tables: menu_items; API: API-MNU-005; UI: UI-MNU-01 |
| FR-010 | M | Keep retired dishes on historical checks | The system shall keep retired dishes on historical checks. **Acceptance:** AC-010 (Section 22). **Trace:** Rules: BR-MNU-01; Tables: menu_items; API: API-MNU-006; UI: UI-MNU-01 |
| FR-011 | M | Resolve the price and recipe for the selected size | The system shall resolve the price and recipe for the selected size. **Acceptance:** AC-011 (Section 22). **Trace:** Rules: BR-MNU-02; Tables: variants; API: API-MNU-012; UI: UI-MNU-02 |
| FR-012 | M | Prevent accidental substitutions between sizes | The system shall prevent accidental substitutions between sizes. **Acceptance:** AC-012 (Section 22). **Trace:** Rules: BR-MNU-02; Tables: variants; API: API-MNU-010; UI: UI-MNU-02 |
| FR-013 | M | Enforce minimum and maximum option counts before sending | The system shall enforce minimum and maximum option counts before sending. **Acceptance:** AC-013 (Section 22). **Trace:** Tables: modifier_groups; API: API-MNU-018; UI: UI-MNU-03 |
| FR-014 | M | Preserve display order for fast counter entry | The system shall preserve display order for fast counter entry. **Acceptance:** AC-014 (Section 22). **Trace:** Tables: modifier_groups; API: API-MNU-016; UI: UI-MNU-03 |
| FR-015 | M | Carry the charged option and its ingredient changes into preparation | The system shall carry the charged option and its ingredient changes into preparation. **Acceptance:** AC-015 (Section 22). **Trace:** Rules: BR-MNU-04; Tables: options; API: API-MNU-024; UI: UI-MNU-04, UI-ORD-05 |
| FR-016 | M | Replace the default ingredient when an alternative is selected | The system shall replace the default ingredient when an alternative is selected. **Acceptance:** AC-016 (Section 22). **Trace:** Rules: BR-MNU-04; Tables: options; API: API-MNU-022; UI: UI-MNU-04, UI-ORD-05 |
| FR-017 | M | Channel availability | The system shall filter menu items and size choices by outlet, channel and scheduled availability before accepting an order. **Acceptance:** AC-017 (Section 22). **Trace:** Tables: menu_items, variants; API: API-MNU-003, API-MNU-010; UI: UI-MNU-01, UI-MNU-02 |
| FR-018 | M | Meal deal routing | The system shall expand a configured combo into separately routed preparation components and a single agreed guest price. **Acceptance:** AC-018 (Section 22). **Trace:** Tables: menu_items, order_lines, ticket_items; API: API-MNU-005, API-ORD-003; UI: UI-MNU-01, UI-ORD-01, UI-ORD-05 |


### 7.3 M03 Prices, deals and charges


*Capabilities:* price books, offers, charges, overrides. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-019 | M | Resolve a single effective price book by channel, outlet and time | The system shall resolve a single effective price book by channel, outlet and time. **Acceptance:** AC-019 (Section 22). **Trace:** Rules: BR-PRC-01; Tables: price_books; API: API-PRC-005; UI: UI-PRC-01 |
| FR-020 | M | Reject overlapping rules with identical priority | The system shall reject overlapping rules with identical priority. **Acceptance:** AC-020 (Section 22). **Trace:** Rules: BR-PRC-01; Tables: price_books; API: API-PRC-003; UI: UI-PRC-01 |
| FR-021 | M | Apply one eligible offer to qualifying quantities under a declared stacking policy | The system shall apply one eligible offer to qualifying quantities under a declared stacking policy. **Acceptance:** AC-021 (Section 22). **Trace:** Rules: BR-PRC-02; Tables: offers; API: API-PRC-011; UI: UI-PRC-02 |
| FR-022 | M | Use a half-open promotional window | The system shall use a half-open promotional window. **Acceptance:** AC-022 (Section 22). **Trace:** Rules: BR-PRC-02; Tables: offers; API: API-PRC-012; UI: UI-PRC-02 |
| FR-023 | M | Calculate service charges using the configured discounted base | The system shall calculate service charges using the configured discounted base. **Acceptance:** AC-023 (Section 22). **Trace:** Tables: charges; API: API-PRC-018; UI: UI-PRC-03 |
| FR-024 | M | Separate inclusive tax from additional tax | The system shall separate inclusive tax from additional tax. **Acceptance:** AC-024 (Section 22). **Trace:** Tables: charges; API: API-PRC-016; UI: UI-PRC-03 |
| FR-025 | M | Require independent approval above the cashier's discount ceiling | The system shall require independent approval above the cashier's discount ceiling. **Acceptance:** AC-025 (Section 22). **Trace:** Tables: overrides; API: API-PRC-024; UI: UI-PRC-04 |
| FR-026 | M | Retain the exact before-and-after amounts | The system shall retain the exact before-and-after amounts. **Acceptance:** AC-026 (Section 22). **Trace:** Tables: overrides; API: API-PRC-025; UI: UI-PRC-04 |


### 7.4 M04 Tables and guest service


*Capabilities:* areas, dining tables, table sessions, seat allocations. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-027 | M | Group tables by outlet and service area | The system shall group tables by outlet and service area. **Acceptance:** AC-027 (Section 22). **Trace:** Rules: BR-FLR-01; Tables: areas; API: API-FLR-005; UI: UI-FLR-01 |
| FR-028 | M | Retire an empty area without removing table history | The system shall retire an empty area without removing table history. **Acceptance:** AC-028 (Section 22). **Trace:** Rules: BR-FLR-01; Tables: areas; API: API-FLR-003; UI: UI-FLR-01 |
| FR-029 | M | Serialize opening a table session across serving devices | The system shall serialize opening a table session across serving devices. **Acceptance:** AC-029 (Section 22). **Trace:** Rules: BR-FLR-02; Tables: dining_tables; API: API-FLR-011; UI: UI-FLR-02 |
| FR-030 | M | Warn before seating more guests than configured capacity | The system shall warn before seating more guests than configured capacity. **Acceptance:** AC-030 (Section 22). **Trace:** Rules: BR-FLR-02; Tables: dining_tables; API: API-FLR-012; UI: UI-FLR-02 |
| FR-031 | M | Transfer an open party without reissuing sent food | The system shall transfer an open party without reissuing sent food. **Acceptance:** AC-031 (Section 22). **Trace:** Tables: table_sessions; API: API-FLR-018; UI: UI-FLR-03 |
| FR-032 | M | Combine compatible open sessions while preserving origin references | The system shall combine compatible open sessions while preserving origin references. **Acceptance:** AC-032 (Section 22). **Trace:** Tables: table_sessions; API: API-FLR-019; UI: UI-FLR-03 |
| FR-033 | M | Assign individual items to guest seats for bill splitting | The system shall assign individual items to guest seats for bill splitting. **Acceptance:** AC-033 (Section 22). **Trace:** Tables: seat_allocations; API: API-FLR-025; UI: UI-FLR-04 |
| FR-034 | M | Retain unassigned shared items until explicitly allocated | The system shall retain unassigned shared items until explicitly allocated. **Acceptance:** AC-034 (Section 22). **Trace:** Tables: seat_allocations; API: API-FLR-023; UI: UI-FLR-04 |


### 7.5 M05 Order entry and fulfillment


*Capabilities:* orders, order lines, line options, handoffs. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-035 | M | Support dine-in, takeaway and delivery with channel-specific required fields | The system shall support dine-in, takeaway and delivery with channel-specific required fields. **Acceptance:** AC-035 (Section 22). **Trace:** Rules: BR-ORD-01; Tables: orders; API: API-ORD-005; UI: UI-ORD-01, UI-ORD-05 |
| FR-036 | M | Send only unsent changes on the next submission | The system shall send only unsent changes on the next submission. **Acceptance:** AC-036 (Section 22). **Trace:** Rules: BR-ORD-01; Tables: orders; API: API-ORD-003; UI: UI-ORD-01, UI-ORD-05 |
| FR-037 | M | Snapshot price, route and requested preparation for each order line | The system shall snapshot price, route and requested preparation for each order line. **Acceptance:** AC-037 (Section 22). **Trace:** Rules: BR-ORD-02; Tables: order_lines; API: API-ORD-011; UI: UI-ORD-02, UI-ORD-05 |
| FR-038 | M | Preserve the original revision when editing sent food | The system shall preserve the original revision when editing sent food. **Acceptance:** AC-038 (Section 22). **Trace:** Rules: BR-ORD-02; Tables: order_lines; API: API-ORD-009; UI: UI-ORD-02, UI-ORD-05 |
| FR-039 | M | Persist each option separately from free-text instructions | The system shall persist each option separately from free-text instructions. **Acceptance:** AC-039 (Section 22). **Trace:** Tables: line_options; API: API-ORD-017; UI: UI-ORD-03 |
| FR-040 | M | Reject options belonging to another menu item | The system shall reject options belonging to another menu item. **Acceptance:** AC-040 (Section 22). **Trace:** Tables: line_options; API: API-ORD-015; UI: UI-ORD-03 |
| FR-041 | M | Show completed and outstanding station items before handoff | The system shall show completed and outstanding station items before handoff. **Acceptance:** AC-041 (Section 22). **Trace:** Tables: handoffs; API: API-ORD-023; UI: UI-ORD-04, UI-KDS-05 |
| FR-042 | M | Record the person and time responsible for release | The system shall record the person and time responsible for release. **Acceptance:** AC-042 (Section 22). **Trace:** Tables: handoffs; API: API-ORD-021; UI: UI-ORD-04, UI-KDS-05 |
| FR-043 | M | Payment and release sequence | The system shall require confirmed payment before releasing a prepay order and allow authorized table rounds before final settlement. **Acceptance:** AC-043 (Section 22). **Trace:** Tables: orders, tenders, tickets; API: API-ORD-003, API-PAY-006; UI: UI-ORD-01, UI-ORD-05, UI-PAY-01, UI-BIL-05 |
| FR-044 | M | Special preparation notes | The system shall preserve a guest-reported dietary request verbatim and require station acknowledgment if the request is flagged for review. **Acceptance:** AC-044 (Section 22). **Trace:** Tables: order_lines, tickets; API: API-ORD-009, API-KDS-011; UI: UI-ORD-02, UI-ORD-05, UI-KDS-02, UI-KDS-05 |


### 7.6 M06 Kitchen and barista display


*Capabilities:* stations, tickets, ticket items, remakes. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-045 | M | Route drinks and hot food to distinct assigned preparation stations | The system shall route drinks and hot food to distinct assigned preparation stations. **Acceptance:** AC-045 (Section 22). **Trace:** Rules: BR-KDS-01; Tables: stations; API: API-KDS-005; UI: UI-KDS-01 |
| FR-046 | M | Use an approved fallback route when the display is unavailable | The system shall use an approved fallback route when the display is unavailable. **Acceptance:** AC-046 (Section 22). **Trace:** Rules: BR-KDS-01; Tables: stations; API: API-KDS-003; UI: UI-KDS-01 |
| FR-047 | M | Deduplicate ticket dispatch by order, station and send revision | The system shall deduplicate ticket dispatch by order, station and send revision. **Acceptance:** AC-047 (Section 22). **Trace:** Rules: BR-KDS-02; Tables: tickets; API: API-KDS-011; UI: UI-KDS-02, UI-KDS-05 |
| FR-048 | M | Retain elapsed preparation time across screen refresh | The system shall retain elapsed preparation time across screen refresh. **Acceptance:** AC-048 (Section 22). **Trace:** Rules: BR-KDS-02; Tables: tickets; API: API-KDS-013; UI: UI-KDS-02, UI-KDS-05 |
| FR-049 | M | Commit one preparation start and one ingredient issue per item revision | The system shall commit one preparation start and one ingredient issue per item revision. **Acceptance:** AC-049 (Section 22). **Trace:** Rules: BR-KDS-03; Tables: ticket_items; API: API-KDS-019; UI: UI-KDS-03, UI-KDS-05 |
| FR-050 | M | Distinguish cancellation before preparation from disposal after start | The system shall distinguish cancellation before preparation from disposal after start. **Acceptance:** AC-050 (Section 22). **Trace:** Rules: BR-KDS-03; Tables: ticket_items; API: API-KDS-017; UI: UI-KDS-03, UI-KDS-05 |
| FR-051 | M | Link a replacement to its original preparation item and reason | The system shall link a replacement to its original preparation item and reason. **Acceptance:** AC-051 (Section 22). **Trace:** Tables: remakes; API: API-KDS-025; UI: UI-KDS-04 |
| FR-052 | M | Charge inventory for actual replacement consumption | The system shall charge inventory for actual replacement consumption. **Acceptance:** AC-052 (Section 22). **Trace:** Tables: remakes; API: API-KDS-023; UI: UI-KDS-04 |
| FR-053 | M | Prep delay escalation | The system shall expose queue age separately from active preparation time and alert the expeditor when the station target expires. **Acceptance:** AC-053 (Section 22). **Trace:** Tables: tickets; API: API-KDS-009; UI: UI-KDS-02, UI-KDS-05 |
| FR-054 | M | Recover missed station work | The system shall reconcile pending jobs and acknowledged ticket revisions after a station reconnects. **Acceptance:** AC-054 (Section 22). **Trace:** Tables: device_jobs, tickets; API: API-RPT-018, API-KDS-011; UI: UI-RPT-04, UI-KDS-02, UI-KDS-05 |


### 7.7 M07 Checks, splitting and receipts


*Capabilities:* checks, check lines, splits, receipts. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-055 | M | Recalculate amounts from server-side line and pricing snapshots | The system shall recalculate amounts from server-side line and pricing snapshots. **Acceptance:** AC-055 (Section 22). **Trace:** Rules: BR-BIL-01; Tables: checks; API: API-BIL-005; UI: UI-BIL-01, UI-ORD-05 |
| FR-056 | M | Block closure while any unapplied balance remains | The system shall block closure while any unapplied balance remains. **Acceptance:** AC-056 (Section 22). **Trace:** Rules: BR-BIL-01; Tables: checks; API: API-BIL-006; UI: UI-BIL-01, UI-ORD-05 |
| FR-057 | M | Allocate each ordered quantity once across active checks | The system shall allocate each ordered quantity once across active checks. **Acceptance:** AC-057 (Section 22). **Trace:** Rules: BR-BIL-02; Tables: check_lines; API: API-BIL-012; UI: UI-BIL-02, UI-BIL-05 |
| FR-058 | M | Distribute order discounts without losing the final minor unit | The system shall distribute order discounts without losing the final minor unit. **Acceptance:** AC-058 (Section 22). **Trace:** Rules: BR-BIL-02; Tables: check_lines; API: API-BIL-010; UI: UI-BIL-02, UI-BIL-05 |
| FR-059 | M | Split an open check by guest, selected item or amount | The system shall split an open check by guest, selected item or amount. **Acceptance:** AC-059 (Section 22). **Trace:** Rules: BR-BIL-03; Tables: splits; API: API-BIL-018; UI: UI-BIL-03, UI-BIL-05 |
| FR-060 | M | Protect paid portions from reassignment | The system shall protect paid portions from reassignment. **Acceptance:** AC-060 (Section 22). **Trace:** Rules: BR-BIL-03; Tables: splits; API: API-BIL-019; UI: UI-BIL-03, UI-BIL-05 |
| FR-061 | M | Generate one numbered final receipt for each settled check | The system shall generate one numbered final receipt for each settled check. **Acceptance:** AC-061 (Section 22). **Trace:** Tables: receipts; API: API-BIL-025; UI: UI-BIL-04, UI-BIL-05 |
| FR-062 | M | Reprint a historical receipt without posting another tender | The system shall reprint a historical receipt without posting another tender. **Acceptance:** AC-062 (Section 22). **Trace:** Tables: receipts; API: API-BIL-026; UI: UI-BIL-04, UI-BIL-05 |
| FR-063 | M | Complimentary item | The system shall retain the charged amount, approved comp and actual preparation history when a supervisor waives a charge. **Acceptance:** AC-063 (Section 22). **Trace:** Tables: overrides, checks, usage_events; API: API-PRC-024, API-BIL-005; UI: UI-PRC-04, UI-BIL-01, UI-ORD-05 |
| FR-064 | M | Close split parents | The system shall exclude split parents from revenue and close a parent only after every child balance is resolved. **Acceptance:** AC-064 (Section 22). **Trace:** Tables: checks, splits, table_sessions; API: API-BIL-018, API-BIL-006; UI: UI-BIL-03, UI-BIL-05, UI-BIL-01, UI-ORD-05 |


### 7.8 M08 Payments and refunds


*Capabilities:* tenders, payment events, refunds, fx rates. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-065 | M | Settle a check using a combination of verified tenders | The system shall settle a check using a combination of verified tenders. **Acceptance:** AC-065 (Section 22). **Trace:** Rules: BR-PAY-01; Tables: tenders; API: API-PAY-005; UI: UI-PAY-01, UI-BIL-05 |
| FR-066 | M | Separate cash received from cash applied | The system shall separate cash received from cash applied. **Acceptance:** AC-066 (Section 22). **Trace:** Rules: BR-PAY-01; Tables: tenders; API: API-PAY-006; UI: UI-PAY-01, UI-BIL-05 |
| FR-067 | M | Authenticate provider events and match merchant, amount and currency | The system shall authenticate provider events and match merchant, amount and currency. **Acceptance:** AC-067 (Section 22). **Trace:** Rules: BR-PAY-02; Tables: payment_events; API: API-PAY-011; UI: UI-PAY-02 |
| FR-068 | M | Record a successful callback only once | The system shall record a successful callback only once. **Acceptance:** AC-068 (Section 22). **Trace:** Rules: BR-PAY-02; Tables: payment_events; API: API-PAY-010; UI: UI-PAY-02 |
| FR-069 | M | Cap approved refunds by the remaining captured amount | The system shall cap approved refunds by the remaining captured amount. **Acceptance:** AC-069 (Section 22). **Trace:** Rules: BR-PAY-03; Tables: refunds; API: API-PAY-016; UI: UI-PAY-03 |
| FR-070 | M | Keep financial refunds independent of ingredient returns | The system shall keep financial refunds independent of ingredient returns. **Acceptance:** AC-070 (Section 22). **Trace:** Rules: BR-PAY-03; Tables: refunds; API: API-PAY-017; UI: UI-PAY-03 |
| FR-071 | M | Snapshot the authorized conversion rate with each foreign tender | The system shall snapshot the authorized conversion rate with each foreign tender. **Acceptance:** AC-071 (Section 22). **Trace:** Tables: fx_rates; API: API-PAY-024; UI: UI-PAY-04 |
| FR-072 | M | Preserve transaction rate after subsequent currency changes | The system shall preserve transaction rate after subsequent currency changes. **Acceptance:** AC-072 (Section 22). **Trace:** Tables: fx_rates; API: API-PAY-022; UI: UI-PAY-04 |


### 7.9 M09 Recipes and batch preparation


*Capabilities:* recipes, components, prep batches, usage events. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-073 | M | Version recipes before changing their ingredient requirements | The system shall version recipes before changing their ingredient requirements. **Acceptance:** AC-073 (Section 22). **Trace:** Rules: BR-REC-01; Tables: recipes; API: API-REC-005; UI: UI-REC-01 |
| FR-074 | M | Prevent two effective recipes for the same variant and preparation time | The system shall prevent two effective recipes for the same variant and preparation time. **Acceptance:** AC-074 (Section 22). **Trace:** Rules: BR-REC-01; Tables: recipes; API: API-REC-006; UI: UI-REC-01 |
| FR-075 | M | Convert each recipe component to the ingredient's base unit | The system shall convert each recipe component to the ingredient's base unit. **Acceptance:** AC-075 (Section 22). **Trace:** Rules: BR-REC-02; Tables: components; API: API-REC-012; UI: UI-REC-02 |
| FR-076 | M | Reject an incompatible unit without an approved conversion | The system shall reject an incompatible unit without an approved conversion. **Acceptance:** AC-076 (Section 22). **Trace:** Rules: BR-REC-02; Tables: components; API: API-REC-010; UI: UI-REC-02 |
| FR-077 | M | Consume source lots and create the actual prepared yield together | The system shall consume source lots and create the actual prepared yield together. **Acceptance:** AC-077 (Section 22). **Trace:** Tables: prep_batches; API: API-REC-018; UI: UI-REC-03 |
| FR-078 | M | Use actual yield to calculate the prepared unit cost | The system shall use actual yield to calculate the prepared unit cost. **Acceptance:** AC-078 (Section 22). **Trace:** Tables: prep_batches; API: API-REC-019; UI: UI-REC-03 |
| FR-079 | M | Apply the frozen recipe and selected substitutions at preparation start | The system shall apply the frozen recipe and selected substitutions at preparation start. **Acceptance:** AC-079 (Section 22). **Trace:** Rules: BR-REC-04; Tables: usage_events; API: API-REC-023; UI: UI-REC-04 |
| FR-080 | M | Reverse only an authorized unconsumed issue | The system shall reverse only an authorized unconsumed issue. **Acceptance:** AC-080 (Section 22). **Trace:** Rules: BR-REC-04; Tables: usage_events; API: API-REC-024; UI: UI-REC-04 |


### 7.10 M10 Ingredients and outlet stock


*Capabilities:* ingredients, lots, movements, locations. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-081 | M | Track each ingredient in its designated base unit and purchase pack size | The system shall track each ingredient in its designated base unit and purchase pack size. **Acceptance:** AC-081 (Section 22). **Trace:** Rules: BR-INV-01; Tables: ingredients; API: API-INV-005; UI: UI-INV-01, UI-INV-05 |
| FR-082 | M | Flag available stock at or below its configured reorder point | The system shall flag available stock at or below its configured reorder point. **Acceptance:** AC-082 (Section 22). **Trace:** Rules: BR-INV-01; Tables: ingredients; API: API-INV-003; UI: UI-INV-01, UI-INV-05 |
| FR-083 | M | Allocate eligible lots in earliest-expiry order with a stable tie-breaker | The system shall allocate eligible lots in earliest-expiry order with a stable tie-breaker. **Acceptance:** AC-083 (Section 22). **Trace:** Rules: BR-INV-02; Tables: lots; API: API-INV-011; UI: UI-INV-02, UI-INV-05 |
| FR-084 | M | Exclude quarantined or expired lots from allocation | The system shall exclude quarantined or expired lots from allocation. **Acceptance:** AC-084 (Section 22). **Trace:** Rules: BR-INV-02; Tables: lots; API: API-INV-012; UI: UI-INV-02, UI-INV-05 |
| FR-085 | M | Append signed movements for receipts, usage, transfer, waste and approved adjustments | The system shall append signed movements for receipts, usage, transfer, waste and approved adjustments. **Acceptance:** AC-085 (Section 22). **Trace:** Tables: movements; API: API-INV-016; UI: UI-INV-03 |
| FR-086 | M | Preserve original movements when correcting an error | The system shall preserve original movements when correcting an error. **Acceptance:** AC-086 (Section 22). **Trace:** Tables: movements; API: API-INV-015; UI: UI-INV-03 |
| FR-087 | M | Separate store, prep, quarantine and transit balances | The system shall separate store, prep, quarantine and transit balances. **Acceptance:** AC-087 (Section 22). **Trace:** Tables: locations; API: API-INV-021; UI: UI-INV-04 |
| FR-088 | M | Prevent retirement while any ingredient balance remains | The system shall prevent retirement while any ingredient balance remains. **Acceptance:** AC-088 (Section 22). **Trace:** Tables: locations; API: API-INV-019; UI: UI-INV-04 |


### 7.11 M11 Purchasing and branch transfers


*Capabilities:* suppliers, purchase orders, goods receipts, transfers. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-089 | M | Require an approved supplier for new purchase commitments | The system shall require an approved supplier for new purchase commitments. **Acceptance:** AC-089 (Section 22). **Trace:** Rules: BR-PUR-01; Tables: suppliers; API: API-PUR-005; UI: UI-PUR-01 |
| FR-090 | M | Retain historic delivery references after suspension | The system shall retain historic delivery references after suspension. **Acceptance:** AC-090 (Section 22). **Trace:** Rules: BR-PUR-01; Tables: suppliers; API: API-PUR-006; UI: UI-PUR-01 |
| FR-091 | M | Authorize order quantities and prices before receiving | The system shall authorize order quantities and prices before receiving. **Acceptance:** AC-091 (Section 22). **Trace:** Rules: BR-PUR-02; Tables: purchase_orders; API: API-PUR-012; UI: UI-PUR-02, UI-INV-05 |
| FR-092 | M | Track outstanding quantities after partial receipt | The system shall track outstanding quantities after partial receipt. **Acceptance:** AC-092 (Section 22). **Trace:** Rules: BR-PUR-02; Tables: purchase_orders; API: API-PUR-013; UI: UI-PUR-02, UI-INV-05 |
| FR-093 | M | Post received ingredients and cost by accepted quantity and pack conversion | The system shall post received ingredients and cost by accepted quantity and pack conversion. **Acceptance:** AC-093 (Section 22). **Trace:** Tables: goods_receipts; API: API-PUR-020; UI: UI-PUR-03 |
| FR-094 | M | Deduplicate supplier delivery references within a merchant | The system shall deduplicate supplier delivery references within a merchant. **Acceptance:** AC-094 (Section 22). **Trace:** Tables: goods_receipts; API: API-PUR-021; UI: UI-PUR-03 |
| FR-095 | M | Track stock between dispatch and destination acceptance | The system shall track stock between dispatch and destination acceptance. **Acceptance:** AC-095 (Section 22). **Trace:** Tables: transfers; API: API-PUR-027; UI: UI-PUR-04 |
| FR-096 | M | Keep unresolved differences visible at the destination | The system shall keep unresolved differences visible at the destination. **Acceptance:** AC-096 (Section 22). **Trace:** Tables: transfers; API: API-PUR-028; UI: UI-PUR-04 |


### 7.12 M12 Waste and stock counts


*Capabilities:* waste, counts, count lines, adjustments. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-097 | M | Distinguish unissued stock waste from ingredients already consumed in preparation | The system shall distinguish unissued stock waste from ingredients already consumed in preparation. **Acceptance:** AC-097 (Section 22). **Trace:** Rules: BR-CNT-01; Tables: waste; API: API-CNT-004; UI: UI-CNT-01 |
| FR-098 | M | Require a reason and unit for spoilage | The system shall require a reason and unit for spoilage. **Acceptance:** AC-098 (Section 22). **Trace:** Rules: BR-CNT-01; Tables: waste; API: API-CNT-003; UI: UI-CNT-01 |
| FR-099 | M | Preserve a count snapshot and isolate movements after its cutoff | The system shall preserve a count snapshot and isolate movements after its cutoff. **Acceptance:** AC-099 (Section 22). **Trace:** Rules: BR-CNT-02; Tables: counts; API: API-CNT-010; UI: UI-CNT-02 |
| FR-100 | M | Hide expected quantities from blind counters | The system shall hide expected quantities from blind counters. **Acceptance:** AC-100 (Section 22). **Trace:** Rules: BR-CNT-02; Tables: counts; API: API-CNT-011; UI: UI-CNT-02 |
| FR-101 | M | Calculate variance as observed less expected in the base unit | The system shall calculate variance as observed less expected in the base unit. **Acceptance:** AC-101 (Section 22). **Trace:** Tables: count_lines; API: API-CNT-016; UI: UI-CNT-03 |
| FR-102 | M | Track a second observation separately from the original | The system shall track a second observation separately from the original. **Acceptance:** AC-102 (Section 22). **Trace:** Tables: count_lines; API: API-CNT-015; UI: UI-CNT-03 |
| FR-103 | M | Require independent authorization for a stock correction | The system shall require independent authorization for a stock correction. **Acceptance:** AC-103 (Section 22). **Trace:** Tables: adjustments; API: API-CNT-022; UI: UI-CNT-04 |
| FR-104 | M | Post one adjustment against an approved variance | The system shall post one adjustment against an approved variance. **Acceptance:** AC-104 (Section 22). **Trace:** Tables: adjustments; API: API-CNT-023; UI: UI-CNT-04 |


### 7.13 M13 Customers and loyalty


*Capabilities:* customers, loyalty rules, point events, consents. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-105 | M | Allow anonymous sales without forcing loyalty enrollment | The system shall allow anonymous sales without forcing loyalty enrollment. **Acceptance:** AC-105 (Section 22). **Trace:** Rules: BR-CRM-01; Tables: customers; API: API-CRM-004; UI: UI-CRM-01 |
| FR-106 | M | Review possible duplicates before merging customer profiles | The system shall review possible duplicates before merging customer profiles. **Acceptance:** AC-106 (Section 22). **Trace:** Rules: BR-CRM-01; Tables: customers; API: API-CRM-003; UI: UI-CRM-01 |
| FR-107 | M | Define eligible net spend and award rounding by program version | The system shall define eligible net spend and award rounding by program version. **Acceptance:** AC-107 (Section 22). **Trace:** Rules: BR-CRM-02; Tables: loyalty_rules; API: API-CRM-010; UI: UI-CRM-02 |
| FR-108 | M | Exclude service charge and tax when the program specifies net food value | The system shall exclude service charge and tax when the program specifies net food value. **Acceptance:** AC-108 (Section 22). **Trace:** Rules: BR-CRM-02; Tables: loyalty_rules; API: API-CRM-008; UI: UI-CRM-02 |
| FR-109 | M | Record award and redemption events once per business reference | The system shall record award and redemption events once per business reference. **Acceptance:** AC-109 (Section 22). **Trace:** Tables: point_events; API: API-CRM-014; UI: UI-CRM-03 |
| FR-110 | M | Reverse the appropriate points after a partial refund | The system shall reverse the appropriate points after a partial refund. **Acceptance:** AC-110 (Section 22). **Trace:** Tables: point_events; API: API-CRM-015; UI: UI-CRM-03 |
| FR-111 | M | Separate pickup notices from promotional opt-ins | The system shall separate pickup notices from promotional opt-ins. **Acceptance:** AC-111 (Section 22). **Trace:** Tables: consents; API: API-CRM-021; UI: UI-CRM-04 |
| FR-112 | M | Verify current permission at dispatch | The system shall verify current permission at dispatch. **Acceptance:** AC-112 (Section 22). **Trace:** Tables: consents; API: API-CRM-019; UI: UI-CRM-04 |


### 7.14 M14 Pickup and delivery


*Capabilities:* channel orders, pickup queue, dispatches, partner settlements. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-113 | M | Deduplicate external orders using outlet, channel and partner reference | The system shall deduplicate external orders using outlet, channel and partner reference. **Acceptance:** AC-113 (Section 22). **Trace:** Rules: BR-DLV-01; Tables: channel_orders; API: API-DLV-005; UI: UI-DLV-01 |
| FR-114 | M | Confirm availability and totals before accepting partner fulfillment | The system shall confirm availability and totals before accepting partner fulfillment. **Acceptance:** AC-114 (Section 22). **Trace:** Rules: BR-DLV-01; Tables: channel_orders; API: API-DLV-006; UI: UI-DLV-01 |
| FR-115 | M | Show a pickup reference without exposing guest details | The system shall show a pickup reference without exposing guest details. **Acceptance:** AC-115 (Section 22). **Trace:** Rules: BR-DLV-02; Tables: pickup_queue; API: API-DLV-012; UI: UI-DLV-02 |
| FR-116 | M | Remove collected orders promptly from the ready list | The system shall remove collected orders promptly from the ready list. **Acceptance:** AC-116 (Section 22). **Trace:** Rules: BR-DLV-02; Tables: pickup_queue; API: API-DLV-013; UI: UI-DLV-02 |
| FR-117 | M | Record courier handoff separately from delivery completion | The system shall record courier handoff separately from delivery completion. **Acceptance:** AC-117 (Section 22). **Trace:** Tables: dispatches; API: API-DLV-019; UI: UI-DLV-03 |
| FR-118 | M | Limit address visibility to authorized delivery staff | The system shall limit address visibility to authorized delivery staff. **Acceptance:** AC-118 (Section 22). **Trace:** Tables: dispatches; API: API-DLV-020; UI: UI-DLV-03 |
| FR-119 | M | Record platform fees separately from gross food sales | The system shall record platform fees separately from gross food sales. **Acceptance:** AC-119 (Section 22). **Trace:** Rules: BR-DLV-04; Tables: partner_settlements; API: API-DLV-026; UI: UI-DLV-04 |
| FR-120 | M | Flag missing or short provider settlement | The system shall flag missing or short provider settlement. **Acceptance:** AC-120 (Section 22). **Trace:** Rules: BR-DLV-04; Tables: partner_settlements; API: API-DLV-024; UI: UI-DLV-04 |


### 7.15 M15 Shift close and accounting


*Capabilities:* shifts, cash entries, closings, journals. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-121 | M | Restrict a register and currency to one open drawer session | The system shall restrict a register and currency to one open drawer session. **Acceptance:** AC-121 (Section 22). **Trace:** Rules: BR-FIN-01; Tables: shifts; API: API-FIN-004; UI: UI-FIN-01, UI-FIN-05 |
| FR-122 | M | Preserve outlet trading date across a midnight shift | The system shall preserve outlet trading date across a midnight shift. **Acceptance:** AC-122 (Section 22). **Trace:** Rules: BR-FIN-01; Tables: shifts; API: API-FIN-003; UI: UI-FIN-01, UI-FIN-05 |
| FR-123 | M | Post signed movements for cash sales, refunds, payouts and drops | The system shall post signed movements for cash sales, refunds, payouts and drops. **Acceptance:** AC-123 (Section 22). **Trace:** Rules: BR-FIN-02; Tables: cash_entries; API: API-FIN-009; UI: UI-FIN-02, UI-FIN-05 |
| FR-124 | M | Exclude verified QR tenders from physical drawer amounts | The system shall exclude verified QR tenders from physical drawer amounts. **Acceptance:** AC-124 (Section 22). **Trace:** Rules: BR-FIN-02; Tables: cash_entries; API: API-FIN-008; UI: UI-FIN-02, UI-FIN-05 |
| FR-125 | M | Calculate drawer difference using cash movements and opening float | The system shall calculate drawer difference using cash movements and opening float. **Acceptance:** AC-125 (Section 22). **Trace:** Rules: BR-FIN-03; Tables: closings; API: API-FIN-014; UI: UI-FIN-03, UI-FIN-05 |
| FR-126 | M | Keep unexplained differences open for review | The system shall keep unexplained differences open for review. **Acceptance:** AC-126 (Section 22). **Trace:** Rules: BR-FIN-03; Tables: closings; API: API-FIN-012; UI: UI-FIN-03, UI-FIN-05 |
| FR-127 | M | Balance each accounting export event within one currency | The system shall balance each accounting export event within one currency. **Acceptance:** AC-127 (Section 22). **Trace:** Tables: journals; API: API-FIN-018; UI: UI-FIN-04 |
| FR-128 | M | Preserve event identifiers on repeated exports | The system shall preserve event identifiers on repeated exports. **Acceptance:** AC-128 (Section 22). **Trace:** Tables: journals; API: API-FIN-017; UI: UI-FIN-04 |


### 7.16 M16 Reporting and audit


*Capabilities:* report runs, audit events, imports, device jobs. *Depends on:* IAM and outlet scope.

| Req ID | Prio | Requirement Title | Detailed Functional Specification |
|---|---|---|---|
| FR-129 | M | Apply the assigned outlet and cost-visibility policy to reports | The system shall apply the assigned outlet and cost-visibility policy to reports. **Acceptance:** AC-129 (Section 22). **Trace:** Rules: BR-RPT-01; Tables: report_runs; API: API-RPT-003; UI: UI-RPT-01 |
| FR-130 | M | Retain filter and cutoff evidence for a saved report | The system shall retain filter and cutoff evidence for a saved report. **Acceptance:** AC-130 (Section 22). **Trace:** Rules: BR-RPT-01; Tables: report_runs; API: API-RPT-002; UI: UI-RPT-01 |
| FR-131 | M | Log changes to prices, recipes, comps, voids, refunds and approvals | The system shall log changes to prices, recipes, comps, voids, refunds and approvals. **Acceptance:** AC-131 (Section 22). **Trace:** Rules: BR-RPT-02; Tables: audit_events; API: API-RPT-007; UI: UI-RPT-02 |
| FR-132 | M | Avoid storing payment credentials in audit detail | The system shall avoid storing payment credentials in audit detail. **Acceptance:** AC-132 (Section 22). **Trace:** Rules: BR-RPT-02; Tables: audit_events; API: API-RPT-006; UI: UI-RPT-02 |
| FR-133 | M | Stage menu, recipe and opening inventory data before live activation | The system shall stage menu, recipe and opening inventory data before live activation. **Acceptance:** AC-133 (Section 22). **Trace:** Tables: imports; API: API-RPT-012; UI: UI-RPT-03 |
| FR-134 | M | Preserve stable source keys on replay | The system shall preserve stable source keys on replay. **Acceptance:** AC-134 (Section 22). **Trace:** Tables: imports; API: API-RPT-013; UI: UI-RPT-03 |
| FR-135 | M | Queue station and receipt output durably alongside the source transaction | The system shall queue station and receipt output durably alongside the source transaction. **Acceptance:** AC-135 (Section 22). **Trace:** Tables: device_jobs; API: API-RPT-017; UI: UI-RPT-04 |
| FR-136 | M | Retry output without repeating a business event | The system shall retry output without repeating a business event. **Acceptance:** AC-136 (Section 22). **Trace:** Tables: device_jobs; API: API-RPT-018; UI: UI-RPT-04 |


## 8. Business Rules


Apply these controls to every branch, including imported transactions. The examples use synthetic prices and fixture policies.

### 8.1 Business Rule Register


| Rule ID | Rule Name | Mandatory Specification | Exceptions and Governance |
|---|---|---|---|
| BR-IAM-01 | Outlets | Assign each outlet its own trading-day cutoff and time zone. With a 04:00 cutoff a 01:30 sale belongs to the preceding trading date. | Protect the historical outlet identity on receipts. Changing the branch display name leaves the last signed-off daily report intact. |
| BR-IAM-02 | Terminals | Pair a register to one approved outlet. A terminal paired to PP01 cannot open a drawer at SR01. | Invalidate a retired terminal's active access. Its next authenticated posting request is denied. |
| BR-MNU-01 | Menu items | Publish bilingual menu names and a preparation destination. A published latte appears in English and Khmer with the same item ID. | Keep retired dishes on historical checks. Retiring a sandwich removes it from new orders and preserves past receipts. |
| BR-MNU-02 | Variants | Resolve the price and recipe for the selected size. Selecting a large latte displays USD 3.00 and the large-cup recipe. | Prevent accidental substitutions between sizes. A sold-out large variant leaves the available regular variant selectable. |
| BR-MNU-04 | Options | Carry the charged option and its ingredient changes into preparation. One extra shot adds USD 0.50 and 9 g of coffee to the selected drink. | Replace the default ingredient when an alternative is selected. Oat substitution removes 180 ml dairy and adds 180 ml oat drink. |
| BR-PRC-01 | Price books | Resolve a single effective price book by channel, outlet and time. An 11:00 dine-in order cannot inherit a delivery-only price. | Reject overlapping rules with identical priority. Two live USD counter books for the same period cannot both publish. |
| BR-PRC-02 | Offers | Apply one eligible offer to qualifying quantities under a declared stacking policy. Two eligible drinks trigger one USD 1 basket discount. | Use a half-open promotional window. An offer ending at 11:00 is excluded at exactly 11:00. |
| BR-FLR-01 | Areas | Group tables by outlet and service area. The terrace filter shows only tables assigned to that terrace. | Retire an empty area without removing table history. A former terrace check still identifies its original area. |
| BR-FLR-02 | Dining tables | Serialize opening a table session across serving devices. Two simultaneous starts on table T04 create one active service session. | Warn before seating more guests than configured capacity. A party of five at a four-seat table requires acknowledgment. |
| BR-ORD-01 | Orders | Support dine-in, takeaway and delivery with channel-specific required fields. A takeaway order receives a pickup reference without requiring a dining table. | Send only unsent changes on the next submission. Adding one cake to two previously sent drinks releases exactly one new preparation item. |
| BR-ORD-02 | Order lines | Snapshot price, route and requested preparation for each order line. Changing tomorrow's latte price leaves today's sent line at USD 3.00. | Preserve the original revision when editing sent food. Changing one sent drink creates a linked amendment requiring station acknowledgment. |
| BR-KDS-01 | Stations | Route drinks and hot food to distinct assigned preparation stations. A latte reaches Bar and a sandwich reaches Kitchen with the same order number. | Use an approved fallback route when the display is unavailable. One failed display delivery queues a single fallback print or supervisor alert. |
| BR-KDS-02 | Tickets | Deduplicate ticket dispatch by order, station and send revision. Repeating the same send three times leaves one logical ticket per station. | Retain elapsed preparation time across screen refresh. A ticket started at 10:00 and finished at 10:06 shows six minutes. |
| BR-KDS-03 | Ticket items | Commit one preparation start and one ingredient issue per item revision. Two devices starting the same latte deduct its ingredients once. | Distinguish cancellation before preparation from disposal after start. An untouched cancelled drink has zero issue and a started discarded drink has one recorded loss. |
| BR-BIL-01 | Checks | Recalculate amounts from server-side line and pricing snapshots. Two USD 3 lattes, one USD 0.50 extra shot and one USD 4.50 sandwich total USD 11 before discount. | Block closure while any unapplied balance remains. A USD 10 bill with USD 4 settled remains open for USD 6. |
| BR-BIL-02 | Check lines | Allocate each ordered quantity once across active checks. A line for two drinks split one each cannot support a third allocation. | Distribute order discounts without losing the final minor unit. Three shares of USD 1 discount sum exactly to USD 1. |
| BR-BIL-03 | Splits | Split an open check by guest, selected item or amount. Splitting USD 10 equally three ways yields USD 3.33, USD 3.33 and USD 3.34. | Protect paid portions from reassignment. A settled child check cannot be merged into another open balance. |
| BR-PAY-01 | Tenders | Settle a check using a combination of verified tenders. USD 4 cash and USD 6 verified QR settle USD 10 with no balance. | Separate cash received from cash applied. USD 12 tendered on a USD 10 bill returns USD 2 change. |
| BR-PAY-02 | Payment events | Authenticate provider events and match merchant, amount and currency. A verified USD 5 event cannot complete a USD 6 QR intent. | Record a successful callback only once. Three identical callbacks post one applied amount and one settlement reference. |
| BR-PAY-03 | Refunds | Cap approved refunds by the remaining captured amount. A USD 6 tender with a prior USD 2 refund has USD 4 available. | Keep financial refunds independent of ingredient returns. Refunding a served latte creates no positive milk or bean movement. |
| BR-REC-01 | Recipes | Version recipes before changing their ingredient requirements. A sent latte using revision 1 retains its 18 g requirement after revision 2 is published. | Prevent two effective recipes for the same variant and preparation time. Overlapping live recipe versions cannot publish. |
| BR-REC-02 | Components | Convert each recipe component to the ingredient's base unit. A component recorded as 0.180 L deducts 180 ml per serving. | Reject an incompatible unit without an approved conversion. A milk recipe cannot silently convert grams to ml. |
| BR-REC-04 | Usage events | Apply the frozen recipe and selected substitutions at preparation start. Two 18 g lattes plus one 9 g extra shot consume 45 g of beans. | Reverse only an authorized unconsumed issue. A proven duplicate manual issue of 18 g is corrected by one linked positive 18 g movement. |
| BR-INV-01 | Ingredients | Track each ingredient in its designated base unit and purchase pack size. Receiving two 1 kg coffee bags creates 2000 g of beans. | Flag available stock at or below its configured reorder point. At 1955 g available and a 2000 g threshold the ingredient appears for replenishment. |
| BR-INV-02 | Lots | Allocate eligible lots in earliest-expiry order with a stable tie-breaker. A 20 g issue uses the earlier eligible lot before a later one. | Exclude quarantined or expired lots from allocation. A quarantined 500 g bag contributes zero available grams. |
| BR-PUR-01 | Suppliers | Require an approved supplier for new purchase commitments. A suspended supplier is excluded from new orders. | Retain historic delivery references after suspension. An existing receipt still displays the supplier used when accepted. |
| BR-PUR-02 | Purchase orders | Authorize order quantities and prices before receiving. An unapproved order cannot receive stock. | Track outstanding quantities after partial receipt. Ten coffee bags ordered and six accepted leave four outstanding. |
| BR-CNT-01 | Waste | Distinguish unissued stock waste from ingredients already consumed in preparation. Logging a discarded prepared latte records loss without issuing its ingredients twice. | Require a reason and unit for spoilage. A 50 ml milk write-off missing a reason cannot post. |
| BR-CNT-02 | Counts | Preserve a count snapshot and isolate movements after its cutoff. A transfer received after cutoff is absent from the original book balance. | Hide expected quantities from blind counters. A counting clerk cannot see expected grams before submission. |
| BR-CRM-01 | Customers | Allow anonymous sales without forcing loyalty enrollment. A guest check completes without a customer ID. | Review possible duplicates before merging customer profiles. Two matching phone numbers never trigger automatic point transfers. |
| BR-CRM-02 | Loyalty rules | Define eligible net spend and award rounding by program version. An illustrative one point per whole USD on USD 10 eligible spend earns 10 points. | Exclude service charge and tax when the program specifies net food value. A USD 10 food bill plus USD 0.50 service still earns 10 fixture points. |
| BR-DLV-01 | Channel orders | Deduplicate external orders using outlet, channel and partner reference. Two arrivals of EXT17 create one internal order. | Confirm availability and totals before accepting partner fulfillment. An unmapped menu code enters review without firing a ticket. |
| BR-DLV-02 | Pickup queue | Show a pickup reference without exposing guest details. The public board shows A017 and no phone number or full name. | Remove collected orders promptly from the ready list. Completing pickup A017 leaves zero active announcements for that order. |
| BR-DLV-04 | Partner settlements | Record platform fees separately from gross food sales. USD 20 gross less USD 3 platform fee yields USD 17 expected remittance. | Flag missing or short provider settlement. USD 16 received against USD 17 expected opens a USD 1 exception. |
| BR-FIN-01 | Shifts | Restrict a register and currency to one open drawer session. Two simultaneous shift starts for the same USD till produce one open shift. | Preserve outlet trading date across a midnight shift. A 01:30 transaction remains on the designated prior business date. |
| BR-FIN-02 | Cash entries | Post signed movements for cash sales, refunds, payouts and drops. A USD 4 cash portion increases expected cash by USD 4. | Exclude verified QR tenders from physical drawer amounts. The USD 6 QR portion has zero effect on counted notes. |
| BR-FIN-03 | Closings | Calculate drawer difference using cash movements and opening float. USD 50 opening plus USD 4 cash less USD 2 payout gives USD 52 expected and USD 51 counted gives minus USD 1. | Keep unexplained differences open for review. A cashier cannot close their own unresolved shortage without the required disposition. |
| BR-RPT-01 | Report runs | Apply the assigned outlet and cost-visibility policy to reports. A single-branch viewer cannot include another outlet's sales. | Retain filter and cutoff evidence for a saved report. A later refund changes a new run while the earlier snapshot remains reproducible. |
| BR-RPT-02 | Audit events | Log changes to prices, recipes, comps, voids, refunds and approvals. One supervisor comp records initiator, approver, amount and reason. | Avoid storing payment credentials in audit detail. A test export contains zero full payment secrets or reusable tokens. |

### 8.2 Pricing order and stock examples

Extend each variant and its charged options by quantity. Apply eligible item promotions first, distribute basket discounts over remaining eligible amounts, then calculate configured charges and tax. Round once at the approved currency boundary. Resolve any minor-unit residual by stable line order. Preserve allocated amounts on the receipt and reuse them in refund calculations.
Two USD 3 lattes with a single USD 0.50 shot and a USD 4.50 sandwich total USD 11. The USD 1 promotion gives USD 10 due. In a separate service exercise, add USD 0.50 service and USD 1.05 tax for USD 11.55. The untaxed base case uses USD 4 cash and USD 6 electronic tender.
At production start, a standard latte uses 18 g and an extra-shot latte uses 27 g, giving 45 g total. The coffee issue costs USD 0.54 at the accepted lot cost of USD 0.012 per gram. An already issued discard is classified as waste without a second deduction. A replacement drink receives its own preparation ID.

## 9. Non-Functional Requirements


Non-functional requirements are measurable. Targets marked "Proposed" are ICT BMC proposals pending stakeholder confirmation (Appendix M). The reference workload for performance targets is defined in NFR rows "Concurrent users" and "Large dataset handling". Security requirements are specified separately in Section 19.

### 9.1 Quality Attribute Requirements


| NFR ID | Category | Attribute | Measurable Requirement Specification |
|---|---|---|---|
| NFR-01 | Performance | Concurrent users | Proposed pilot load is 30 active tills, 20 service tablets and 20 station screens across five outlets for 30 minutes, with fewer than 1% server errors. |
| NFR-02 | Performance | Large dataset handling | With 2 million historical checks and 10 million order lines, exact receipt lookup completes within 1 second at p95. |
| NFR-03 | Performance | Menu browsing | Load a cached 300-item outlet menu within 1.5 seconds at p95 on the approved terminal. |
| NFR-04 | Performance | Basket totals | Recalculate 25 lines with options, offers and service charges within 500 ms at p95. |
| NFR-05 | Performance | Station delivery | Display a committed send on every connected destination within 2 seconds at p95 under pilot load. |
| NFR-06 | Performance | Cash checkout | Commit a ten-line cash transaction within 2 seconds at p95, excluding paper output. |
| NFR-07 | Performance | Close report | Calculate a 1,000-entry register summary within 5 seconds at p95. |
| NFR-08 | Availability | Trading availability | Proposed monthly availability is 99.5% for ordering, preparation acknowledgment and settlement during scheduled trading hours. |
| NFR-09 | Availability | Printer fault | A disconnected printer shall leave every posted receipt retrievable throughout a 30-minute fault drill. |
| NFR-10 | Reliability | Kitchen replay | One hundred identical submit retries produce one logical ticket per required station and revision. |
| NFR-11 | Reliability | Concurrent editing | In 50 simultaneous line-edit pairs, preserve one valid revision and show a conflict for each stale write. |
| NFR-12 | Reliability | Prep event replay | One hundred replays of the same production start yield one set of component issues. |
| NFR-13 | Reliability | Callback replay | Repeated delivery of one payment success 100 times yields one posted tender. |
| NFR-14 | Reliability | Open shift recovery | Recover pending checks and their current station status within 60 seconds after terminal reconnection on the pilot network. |
| NFR-15 | Reliability | Partial payment | Across 20 injected disconnects between tenders, recover each previously applied amount and the exact unpaid remainder. |
| NFR-16 | Scalability | Peak ordering | At twice the reference ordering load with extra workers, station delivery stays below 4 seconds at p95. |
| NFR-17 | Maintainability | Menu revisions | Run fixed-price, modifier, combo, recipe substitution and historical reprint fixtures on every price-engine release. |
| NFR-18 | Maintainability | Schema upgrades | Rehearse forward migration and roll back to a compatible recovery point using a prior-release copy before launch. |
| NFR-19 | Usability | Counter speed | Four of five trained cashiers enter two modified drinks and a sandwich and settle cash within 60 seconds. |
| NFR-20 | Usability | Bar task | Five pilot baristas can identify the extra-shot drink and its milk selection in ten mixed tickets without opening the financial check. |
| NFR-21 | Usability | Table service | Four of five trained servers move a party and add one round within 45 seconds without resending the first round. |
| NFR-22 | Accessibility | Keyboard | Complete menu search, modifier choice, payment and reprint using keyboard navigation alone. |
| NFR-23 | Accessibility | Status | Display text labels alongside color for pending, preparing, ready, late and cancelled items. |
| NFR-24 | Accessibility | Touch controls | Use a proposed minimum 44 by 44 CSS pixel target for primary station and checkout actions on supported touch screens. |
| NFR-25 | Compatibility | Browser matrix | Verify checkout and shift close on the approved desktop browsers and service tablet configuration before release. |
| NFR-26 | Compatibility | Output devices | Print ten bilingual test receipts and ten station slips without clipping modifier text or totals on each approved paper width. |
| NFR-27 | Localization | Khmer display | A native reviewer verifies 30 menu labels, ten preparation notes and three bilingual receipt examples. |
| NFR-28 | Localization | Business date | Apply the outlet cutoff correctly to tests one second before, exactly at and one second after local rollover. |
| NFR-29 | Localization | Currencies | Reproduce both tender and settlement amounts with the stored rate on all dual-currency fixtures. |
| NFR-30 | Data | Unit arithmetic | One thousand 0.001 kg inputs yield exactly 1000 g in an ingredient measured in grams. |
| NFR-31 | Data | Rounding | All three-way split fixtures reconcile child amounts to the source check with zero unassigned minor units. |
| NFR-32 | Data | Recipe lineage | Resolve each of 50 sampled issues to the frozen recipe or the corresponding batch, plus its consumed lot. |
| NFR-33 | Data | Import replay | Reprocessing 5,000 unchanged menu and inventory records adds zero duplicate master records. |
| NFR-34 | Privacy | Kitchen projection | All kitchen responses exclude addresses, contact numbers, loyalty balances and payment credentials. |
| NFR-35 | Privacy | Public pickup | In all pilot pickup fixtures expose only the public code and operational collection state. |
| NFR-36 | Auditability | Exceptions | Trace each of 30 sampled voids, remakes and restricted discounts to an actor, reason and source revision. |
| NFR-37 | Auditability | Tender evidence | Link every submitted refund in the acceptance dataset to a verified source tender and remaining refundable balance. |
| NFR-38 | Operability | Station backlog | Alert the expediter when an online destination has failed to acknowledge a send for the proposed 30-second threshold. |
| NFR-39 | Operability | Payment uncertainty | Alert finance within five minutes after the agreed pending-payment age threshold is exceeded. |
| NFR-40 | Operability | Stock drift | Rebuild balances daily from signed stock entries and report every discrepancy by outlet and lot. |
| NFR-41 | Backup | Recovery point | Proposed recovery point is at most 15 minutes of database changes, tested with an isolated recovery exercise. |
| NFR-42 | Backup | Recovery time | Restore open orders, prior checks and private receipt artifacts within four hours in the pilot exercise. |
| NFR-43 | Deployment | Branch readiness | Require one test order for each active route, one refund, one interrupted print and one till close before live sales. |
| NFR-44 | Portability | On-premises test | Install on a clean approved Docker host and complete a local-network counter-to-kitchen transaction. |
| NFR-45 | Supportability | Trace lookup | Locate a disputed check, its ticket revisions and payment references within five minutes using a receipt identifier. |


### 9.2 Localization and currency


| ID | Requirement |
|---|---|
| LOC-01 | Support English and Khmer names, modifier labels, station instructions and guest receipts. Preserve original Unicode spelling. |
| LOC-02 | Record UTC instants. Render outlet-local pickup time and trading date using Asia/Phnom_Penh by default. |
| LOC-03 | Support USD and KHR with explicit tender currency, conversion direction and rate version. Keep cash drawers separate. |
| LOC-04 | Store recipe units and purchase packs separately. Display grams, milliliters and each counts with the appropriate precision. |
| LOC-05 | Configure tax, service charges and rounding by outlet and effective date. The 10% tax exercise is an example for review. |

## 10. Database Design


### 10.1 Ownership and common fields

Use UUID primary keys, merchant ownership and outlet context for operational records. Tenant-wide catalogue records may have outlet availability overrides. Composite foreign keys enforce the same merchant and valid outlet linkage. Record timestamps and actors for all writes, row versions for mutable records and document numbers and states for operational headers. Keep posted cash, usage, stock and point histories append-only.
Sale amounts, tender amounts, currency codes and conversion rates retain their original precision. Store the version of the menu, recipe, promotion and tax policy at the transaction boundary. Each time-sensitive calculation uses the server clock.

### 10.2 Normalized PostgreSQL Table Specifications


The data dictionary defines 64 tables. Each table lists its standard columns followed by table-specific columns; audit and versioning columns follow the kind definitions in Section 10.1. Store original transaction evidence and use tenant-scoped foreign keys. Current balances can be rebuilt from posted movements.

#### 10.2.1 outlets


Outlets for outlet administration. Module: M01 Outlet administration. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| code | TEXT | - | N | - | Code. |
| name | TEXT | - | N | - | Name. |
| zone | TEXT | - | N | - | Zone. |
| trading_cutoff | TEXT | - | N | - | Trading cutoff. |
| base_currency | TEXT | - | N | - | Base currency. |


#### 10.2.2 terminals


Terminals for outlet administration. Module: M01 Outlet administration. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| terminal_code | TEXT | IDX | N | - | Terminal code. |
| printer_profile | TEXT | - | N | - | Printer profile. |
| enabled | BOOLEAN | - | N | - | Enabled. |


#### 10.2.3 users


Users for outlet administration. Module: M01 Outlet administration. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| login_name | TEXT | - | N | - | Login name. |
| enabled | BOOLEAN | - | N | - | Enabled. |
| mfa_enabled | BOOLEAN | - | N | - | Mfa enabled. |


#### 10.2.4 grants


Grants for outlet administration. Module: M01 Outlet administration. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| user_id | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| role_code | TEXT | IDX | N | - | Role code. |
| valid_from | TIMESTAMPTZ | - | N | - | Valid from. UTC instant. |
| valid_until | TIMESTAMPTZ | - | Y | - | Valid until. UTC instant. |


#### 10.2.5 menu_items


Menu items for menu and modifiers. Module: M02 Menu and modifiers. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| sku | TEXT | - | N | - | Sku. |
| category | TEXT | - | N | - | Category. |
| label_en | TEXT | - | N | - | Label en. |
| label_km | TEXT | - | N | - | Label km. |
| station_id | UUID | FK→stations; IDX | N | - | Reference to stations in this merchant. |
| active | BOOLEAN | - | N | - | Active. |
| category_sort | INTEGER | - | N | - | Category sort. |
| availability | JSONB | - | N | - | Availability. |


#### 10.2.6 variants


Variants for menu and modifiers. Module: M02 Menu and modifiers. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| item_id | UUID | FK→menu_items; IDX | N | - | Reference to menu items in this merchant. |
| size_code | TEXT | IDX | N | - | Size code. |
| price | NUMERIC(18,4) | - | N | - | Price. In document currency. |
| currency | TEXT | - | N | - | Currency. |
| barcode | TEXT | - | Y | - | Barcode. |
| available | BOOLEAN | - | N | - | Available. |


#### 10.2.7 modifier_groups


Modifier groups for menu and modifiers. Module: M02 Menu and modifiers. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| item_id | UUID | FK→menu_items; IDX | N | - | Reference to menu items in this merchant. |
| group_name | TEXT | - | N | - | Group name. |
| min_choices | INTEGER | - | N | - | Min choices. |
| max_choices | INTEGER | - | N | - | Max choices. |
| sort_order | INTEGER | - | N | - | Sort order. |


#### 10.2.8 options


Options for menu and modifiers. Module: M02 Menu and modifiers. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| group_id | UUID | FK→modifier_groups; IDX | N | - | Reference to modifier groups in this merchant. |
| option_code | TEXT | IDX | N | - | Option code. |
| price_delta | NUMERIC(18,4) | - | N | - | Price delta. In document currency. |
| ingredient_delta | JSONB | - | N | - | Ingredient delta. |
| active | BOOLEAN | - | N | - | Active. |


#### 10.2.9 price_books


Price books for prices, deals and charges. Module: M03 Prices, deals and charges. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| channel | TEXT | - | N | - | Channel. |
| currency | TEXT | - | N | - | Currency. |
| valid_from | TIMESTAMPTZ | - | N | - | Valid from. UTC instant. |
| valid_until | TIMESTAMPTZ | - | Y | - | Valid until. UTC instant. |
| priority | INTEGER | - | N | - | Priority. |
| prices | JSONB | - | N | - | Prices. |


#### 10.2.10 offers


Offers for prices, deals and charges. Module: M03 Prices, deals and charges. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| code | TEXT | - | N | - | Code. |
| starts_at | TIMESTAMPTZ | IDX | N | - | Starts at. UTC instant. |
| ends_at | TIMESTAMPTZ | IDX | N | - | Ends at. UTC instant. |
| eligibility | JSONB | - | N | - | Eligibility. |
| amount | NUMERIC(18,4) | - | N | - | Amount. In document currency. |
| stacking_code | TEXT | IDX | N | - | Stacking code. |


#### 10.2.11 charges


Charges for prices, deals and charges. Module: M03 Prices, deals and charges. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| charge_type | TEXT | - | N | - | Charge type. |
| basis | TEXT | - | N | - | Basis. |
| rate | NUMERIC(18,8) | - | N | - | Rate. Store exact rate at event time. |
| tax_mode | TEXT | - | N | - | Tax mode. |


#### 10.2.12 overrides


Overrides for prices, deals and charges. Module: M03 Prices, deals and charges. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| line_id | UUID | FK→order_lines; IDX | N | - | Reference to order lines in this merchant. |
| requested_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| approved_by | UUID | FK→users; IDX | Y | - | Reference to users in this merchant. |
| reason | TEXT | - | N | - | Reason. |
| amount | NUMERIC(18,4) | - | N | - | Amount. In document currency. |


#### 10.2.13 areas


Areas for tables and guest service. Module: M04 Tables and guest service. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| name | TEXT | - | N | - | Name. |
| display_order | INTEGER | - | N | - | Display order. |


#### 10.2.14 dining_tables


Dining tables for tables and guest service. Module: M04 Tables and guest service. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| area_id | UUID | FK→areas; IDX | N | - | Reference to areas in this merchant. |
| label | TEXT | - | N | - | Label. |
| seats | INTEGER | - | N | - | Seats. |
| map_position | JSONB | - | N | - | Map position. |


#### 10.2.15 table_sessions


Table sessions for tables and guest service. Module: M04 Tables and guest service. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| table_id | UUID | FK→dining_tables; IDX | N | - | Reference to dining tables in this merchant. |
| server_id | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| guests | INTEGER | - | N | - | Guests. |
| opened_at | TIMESTAMPTZ | IDX | N | - | Opened at. UTC instant. |
| prior_session_id | UUID | FK→table_sessions; IDX | Y | - | Reference to table sessions in this merchant. |


#### 10.2.16 seat_allocations


Seat allocations for tables and guest service. Module: M04 Tables and guest service. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| session_id | UUID | FK→table_sessions; IDX | N | - | Reference to table sessions in this merchant. |
| line_id | UUID | FK→order_lines; IDX | N | - | Reference to order lines in this merchant. |
| seat_no | INTEGER | IDX | N | - | Seat no. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |


#### 10.2.17 orders


Orders for order entry and fulfillment. Module: M05 Order entry and fulfillment. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| terminal_id | UUID | FK→terminals; IDX | N | - | Reference to terminals in this merchant. |
| session_id | UUID | FK→table_sessions; IDX | Y | - | Reference to table sessions in this merchant. |
| channel | TEXT | - | N | - | Channel. |
| pickup_no | TEXT | IDX | Y | - | Pickup no. |
| business_date | DATE | - | N | - | Business date. |
| customer_id | UUID | FK→customers; IDX | Y | - | Reference to customers in this merchant. |
| order_version | INTEGER | - | N | - | Order version. |
| service_policy | TEXT | - | N | - | Service policy. |
| send_revision | INTEGER | - | N | - | Send revision. |


#### 10.2.18 order_lines


Order lines for order entry and fulfillment. Module: M05 Order entry and fulfillment. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| variant_id | UUID | FK→variants; IDX | N | - | Reference to variants in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| unit_price | NUMERIC(18,4) | - | N | - | Unit price. In document currency. |
| recipe_id | UUID | FK→recipes; IDX | Y | - | Reference to recipes in this merchant. |
| note | TEXT | - | Y | - | Note. |
| revision | INTEGER | - | N | - | Revision. |
| option_snapshot | JSONB | - | N | - | Option snapshot. |
| route_snapshot | JSONB | - | N | - | Route snapshot. |
| billable_qty | NUMERIC(18,6) | - | N | - | Billable qty. Record source precision and unit. |


#### 10.2.19 line_options


Line options for order entry and fulfillment. Module: M05 Order entry and fulfillment. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| line_id | UUID | FK→order_lines; IDX | N | - | Reference to order lines in this merchant. |
| option_id | UUID | FK→options; IDX | N | - | Reference to options in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| price_delta | NUMERIC(18,4) | - | N | - | Price delta. In document currency. |
| preparation_text | TEXT | - | N | - | Preparation text. |


#### 10.2.20 handoffs


Handoffs for order entry and fulfillment. Module: M05 Order entry and fulfillment. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| actor_id | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| handoff_type | TEXT | - | N | - | Handoff type. |
| confirmed_at | TIMESTAMPTZ | IDX | N | - | Confirmed at. UTC instant. |
| recipient_ref | TEXT | IDX | Y | - | Recipient ref. |
| item_refs | JSONB | - | N | - | Item refs. |


#### 10.2.21 stations


Stations for kitchen and barista display. Module: M06 Kitchen and barista display. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| name | TEXT | - | N | - | Name. |
| device_profile | TEXT | - | N | - | Device profile. |
| fallback_printer | TEXT | - | Y | - | Fallback printer. |


#### 10.2.22 tickets


Tickets for kitchen and barista display. Module: M06 Kitchen and barista display. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| station_id | UUID | FK→stations; IDX | N | - | Reference to stations in this merchant. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| send_key | TEXT | - | N | - | Send key. |
| sent_at | TIMESTAMPTZ | IDX | N | - | Sent at. UTC instant. |
| acknowledged_at | TIMESTAMPTZ | IDX | Y | - | Acknowledged at. UTC instant. |
| started_at | TIMESTAMPTZ | IDX | Y | - | Started at. UTC instant. |
| ready_at | TIMESTAMPTZ | IDX | Y | - | Ready at. UTC instant. |


#### 10.2.23 ticket_items


Ticket items for kitchen and barista display. Module: M06 Kitchen and barista display. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| ticket_id | UUID | FK→tickets; IDX | N | - | Reference to tickets in this merchant. |
| line_id | UUID | FK→order_lines; IDX | N | - | Reference to order lines in this merchant. |
| line_revision | INTEGER | - | N | - | Line revision. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| state_code | TEXT | IDX | N | - | State code. |
| attempt_key | TEXT | - | N | - | Attempt key. |
| started_at | TIMESTAMPTZ | IDX | Y | - | Started at. UTC instant. |
| ready_at | TIMESTAMPTZ | IDX | Y | - | Ready at. UTC instant. |


#### 10.2.24 remakes


Remakes for kitchen and barista display. Module: M06 Kitchen and barista display. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| ticket_item_id | UUID | FK→ticket_items; IDX | N | - | Reference to ticket items in this merchant. |
| reason | TEXT | - | N | - | Reason. |
| approved_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| replacement_id | UUID | FK→ticket_items; IDX | Y | - | Reference to ticket items in this merchant. |
| requested_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |


#### 10.2.25 checks


Checks for checks, splitting and receipts. Module: M07 Checks, splitting and receipts. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| currency | TEXT | - | N | - | Currency. |
| subtotal | NUMERIC(18,4) | - | N | - | Subtotal. In document currency. |
| discount | NUMERIC(18,4) | - | N | - | Discount. In document currency. |
| service | NUMERIC(18,4) | - | N | - | Service. In document currency. |
| tax | NUMERIC(18,4) | - | N | - | Tax. In document currency. |
| total | NUMERIC(18,4) | - | N | - | Total. In document currency. |
| parent_id | UUID | FK→checks; IDX | Y | - | Reference to checks in this merchant. |
| pricing_snapshot | JSONB | - | N | - | Pricing snapshot. |


#### 10.2.26 check_lines


Check lines for checks, splitting and receipts. Module: M07 Checks, splitting and receipts. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| check_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| line_id | UUID | FK→order_lines; IDX | N | - | Reference to order lines in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| net | NUMERIC(18,4) | - | N | - | Net. In document currency. |
| allocated_discount | NUMERIC(18,4) | - | N | - | Allocated discount. In document currency. |


#### 10.2.27 splits


Splits for checks, splitting and receipts. Module: M07 Checks, splitting and receipts. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| source_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| target_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| split_method | TEXT | - | N | - | Split method. |
| amount | NUMERIC(18,4) | - | N | - | Amount. In document currency. |


#### 10.2.28 receipts


Receipts for checks, splitting and receipts. Module: M07 Checks, splitting and receipts. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| check_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| receipt_no | TEXT | IDX | N | - | Receipt no. |
| snapshot | JSONB | - | N | - | Snapshot. |
| locale | TEXT | - | N | - | Locale. |
| issued_at | TIMESTAMPTZ | IDX | N | - | Issued at. UTC instant. |
| template_version | INTEGER | - | N | - | Template version. |


#### 10.2.29 tenders


Tenders for payments and refunds. Module: M08 Payments and refunds. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| check_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| shift_id | UUID | FK→shifts; IDX | N | - | Reference to shifts in this merchant. |
| method | TEXT | - | N | - | Method. |
| currency | TEXT | - | N | - | Currency. |
| received | NUMERIC(18,4) | - | N | - | Received. In document currency. |
| applied | NUMERIC(18,4) | - | N | - | Applied. In document currency. |
| change_amount | NUMERIC(18,4) | - | N | - | Change amount. In document currency. |
| operation_key | TEXT | - | N | - | Operation key. |
| fx_id | UUID | FK→fx_rates; IDX | Y | - | Reference to fx rates in this merchant. |
| provider_ref | TEXT | IDX | Y | - | Provider ref. |


#### 10.2.30 payment_events


Payment events for payments and refunds. Module: M08 Payments and refunds. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| tender_id | UUID | FK→tenders; IDX | Y | - | Reference to tenders in this merchant. |
| provider_ref | TEXT | IDX | N | - | Provider ref. |
| event_key | TEXT | - | N | - | Event key. |
| amount | NUMERIC(18,4) | - | N | - | Amount. In document currency. |
| currency | TEXT | - | N | - | Currency. |
| outcome | TEXT | - | N | - | Outcome. |
| received_at | TIMESTAMPTZ | IDX | N | - | Received at. UTC instant. |
| resolution_code | TEXT | IDX | Y | - | Resolution code. |


#### 10.2.31 refunds


Refunds for payments and refunds. Module: M08 Payments and refunds. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| tender_id | UUID | FK→tenders; IDX | N | - | Reference to tenders in this merchant. |
| requested_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| approved_by | UUID | FK→users; IDX | Y | - | Reference to users in this merchant. |
| amount | NUMERIC(18,4) | - | N | - | Amount. In document currency. |
| reason | TEXT | - | N | - | Reason. |
| operation_key | TEXT | - | N | - | Operation key. |
| provider_ref | TEXT | IDX | Y | - | Provider ref. |
| check_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |


#### 10.2.32 fx_rates


Fx rates for payments and refunds. Module: M08 Payments and refunds. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| from_currency | TEXT | - | N | - | From currency. |
| to_currency | TEXT | - | N | - | To currency. |
| rate | NUMERIC(18,8) | - | N | - | Rate. Store exact rate at event time. |
| effective_at | TIMESTAMPTZ | IDX | N | - | Effective at. UTC instant. |


#### 10.2.33 recipes


Recipes for recipes and batch preparation. Module: M09 Recipes and batch preparation. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| variant_id | UUID | FK→variants; IDX | N | - | Reference to variants in this merchant. |
| revision | INTEGER | - | N | - | Revision. |
| servings | NUMERIC(18,6) | - | N | - | Servings. Record source precision and unit. |
| valid_from | TIMESTAMPTZ | - | N | - | Valid from. UTC instant. |
| yield_unit | TEXT | - | N | - | Yield unit. |


#### 10.2.34 components


Components for recipes and batch preparation. Module: M09 Recipes and batch preparation. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| recipe_id | UUID | FK→recipes; IDX | N | - | Reference to recipes in this merchant. |
| ingredient_id | UUID | FK→ingredients; IDX | N | - | Reference to ingredients in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| unit_code | TEXT | IDX | N | - | Unit code. |
| loss_factor | NUMERIC(18,8) | - | N | - | Loss factor. Store exact rate at event time. |


#### 10.2.35 prep_batches


Prep batches for recipes and batch preparation. Module: M09 Recipes and batch preparation. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| recipe_id | UUID | FK→recipes; IDX | N | - | Reference to recipes in this merchant. |
| output_lot_id | UUID | FK→lots; IDX | Y | - | Reference to lots in this merchant. |
| planned_yield | NUMERIC(18,6) | - | N | - | Planned yield. Record source precision and unit. |
| actual_yield | NUMERIC(18,6) | - | N | - | Actual yield. Record source precision and unit. |
| total_cost | NUMERIC(18,6) | - | N | - | Total cost. Historical cost basis. |


#### 10.2.36 usage_events


Usage events for recipes and batch preparation. Module: M09 Recipes and batch preparation. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| ticket_item_id | UUID | FK→ticket_items; IDX | Y | - | Reference to ticket items in this merchant. |
| batch_id | UUID | FK→prep_batches; IDX | Y | - | Reference to prep batches in this merchant. |
| ingredient_id | UUID | FK→ingredients; IDX | N | - | Reference to ingredients in this merchant. |
| lot_id | UUID | FK→lots; IDX | N | - | Reference to lots in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| event_key | TEXT | - | N | - | Event key. |
| component_id | UUID | FK→components; IDX | Y | - | Reference to components in this merchant. |
| movement_id | UUID | FK→movements; IDX | N | - | Reference to movements in this merchant. |


#### 10.2.37 ingredients


Ingredients for ingredients and outlet stock. Module: M10 Ingredients and outlet stock. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| sku | TEXT | - | N | - | Sku. |
| name | TEXT | - | N | - | Name. |
| base_unit | TEXT | - | N | - | Base unit. |
| reorder_level | NUMERIC(18,6) | - | N | - | Reorder level. Record source precision and unit. |
| average_cost | NUMERIC(18,6) | - | N | - | Average cost. Historical cost basis. |
| purchase_pack | NUMERIC(18,6) | - | N | - | Purchase pack. Record source precision and unit. |


#### 10.2.38 lots


Lots for ingredients and outlet stock. Module: M10 Ingredients and outlet stock. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| ingredient_id | UUID | FK→ingredients; IDX | N | - | Reference to ingredients in this merchant. |
| location_id | UUID | FK→locations; IDX | N | - | Reference to locations in this merchant. |
| lot_code | TEXT | IDX | N | - | Lot code. |
| expiry | DATE | - | Y | - | Expiry. |
| received_at | TIMESTAMPTZ | IDX | N | - | Received at. UTC instant. |
| state_code | TEXT | IDX | N | - | State code. |
| unit_cost | NUMERIC(18,6) | - | N | - | Unit cost. Historical cost basis. |
| eligible_from | TIMESTAMPTZ | - | N | - | Eligible from. UTC instant. |


#### 10.2.39 movements


Movements for ingredients and outlet stock. Module: M10 Ingredients and outlet stock. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| lot_id | UUID | FK→lots; IDX | N | - | Reference to lots in this merchant. |
| signed_qty | NUMERIC(18,6) | - | N | - | Signed qty. Record source precision and unit. |
| source_ref | TEXT | IDX | N | - | Source ref. |
| event_type | TEXT | - | N | - | Event type. |
| occurred_at | TIMESTAMPTZ | IDX | N | - | Occurred at. UTC instant. |
| reversal_id | UUID | FK→movements; IDX | Y | - | Reference to movements in this merchant. |


#### 10.2.40 locations


Locations for ingredients and outlet stock. Module: M10 Ingredients and outlet stock. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| location_code | TEXT | IDX | N | - | Location code. |
| location_type | TEXT | - | N | - | Location type. |


#### 10.2.41 suppliers


Suppliers for purchasing and branch transfers. Module: M11 Purchasing and branch transfers. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| supplier_code | TEXT | IDX | N | - | Supplier code. |
| name | TEXT | - | N | - | Name. |
| currency | TEXT | - | N | - | Currency. |
| approved | BOOLEAN | - | N | - | Approved. |


#### 10.2.42 purchase_orders


Purchase orders for purchasing and branch transfers. Module: M11 Purchasing and branch transfers. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| supplier_id | UUID | FK→suppliers; IDX | N | - | Reference to suppliers in this merchant. |
| outlet_id | UUID | FK→outlets; IDX | N | - | Reference to outlets in this merchant. |
| expected_at | TIMESTAMPTZ | IDX | N | - | Expected at. UTC instant. |
| ordered_lines | JSONB | - | N | - | Ordered lines. |
| currency | TEXT | - | N | - | Currency. |


#### 10.2.43 goods_receipts


Goods receipts for purchasing and branch transfers. Module: M11 Purchasing and branch transfers. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| purchase_id | UUID | FK→purchase_orders; IDX | N | - | Reference to purchase orders in this merchant. |
| supplier_ref | TEXT | IDX | N | - | Supplier ref. |
| accepted_lines | JSONB | - | N | - | Accepted lines. |
| total | NUMERIC(18,4) | - | N | - | Total. In document currency. |


#### 10.2.44 transfers


Transfers for purchasing and branch transfers. Module: M11 Purchasing and branch transfers. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| from_id | UUID | FK→locations; IDX | N | - | Reference to locations in this merchant. |
| to_id | UUID | FK→locations; IDX | N | - | Reference to locations in this merchant. |
| dispatched_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| received_by | UUID | FK→users; IDX | Y | - | Reference to users in this merchant. |
| lines | JSONB | - | N | - | Lines. |
| received_lines | JSONB | - | Y | - | Received lines. |


#### 10.2.45 waste


Waste for waste and stock counts. Module: M12 Waste and stock counts. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| lot_id | UUID | FK→lots; IDX | N | - | Reference to lots in this merchant. |
| ticket_item_id | UUID | FK→ticket_items; IDX | Y | - | Reference to ticket items in this merchant. |
| quantity | NUMERIC(18,6) | - | N | - | Quantity. Record source precision and unit. |
| reason_code | TEXT | IDX | N | - | Reason code. |
| already_issued | BOOLEAN | - | N | - | Already issued. |


#### 10.2.46 counts


Counts for waste and stock counts. Module: M12 Waste and stock counts. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| location_id | UUID | FK→locations; IDX | N | - | Reference to locations in this merchant. |
| cutoff_at | TIMESTAMPTZ | IDX | N | - | Cutoff at. UTC instant. |
| counted_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| scope_code | TEXT | IDX | N | - | Scope code. |


#### 10.2.47 count_lines


Count lines for waste and stock counts. Module: M12 Waste and stock counts. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| count_id | UUID | FK→counts; IDX | N | - | Reference to counts in this merchant. |
| ingredient_id | UUID | FK→ingredients; IDX | N | - | Reference to ingredients in this merchant. |
| counted_qty | NUMERIC(18,6) | - | N | - | Counted qty. Record source precision and unit. |
| expected_qty | NUMERIC(18,6) | - | N | - | Expected qty. Record source precision and unit. |
| pass_no | INTEGER | IDX | N | - | Pass no. |
| observer_id | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |


#### 10.2.48 adjustments


Adjustments for waste and stock counts. Module: M12 Waste and stock counts. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| line_id | UUID | FK→count_lines; IDX | N | - | Reference to count lines in this merchant. |
| requested_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| approved_by | UUID | FK→users; IDX | Y | - | Reference to users in this merchant. |
| delta | NUMERIC(18,6) | - | N | - | Delta. Record source precision and unit. |
| reason_code | TEXT | IDX | N | - | Reason code. |
| movement_ref | TEXT | IDX | Y | - | Movement ref. |


#### 10.2.49 customers


Customers for customers and loyalty. Module: M13 Customers and loyalty. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| customer_no | TEXT | IDX | N | - | Customer no. |
| name | TEXT | - | N | - | Name. |
| phone | TEXT | - | Y | - | Phone. |
| locale | TEXT | - | N | - | Locale. |
| merged_to | UUID | FK→customers; IDX | Y | - | Reference to customers in this merchant. |


#### 10.2.50 loyalty_rules


Loyalty rules for customers and loyalty. Module: M13 Customers and loyalty. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| points_per_unit | NUMERIC(18,8) | - | N | - | Points per unit. Store exact rate at event time. |
| minimum_spend | NUMERIC(18,4) | - | N | - | Minimum spend. In document currency. |
| version | INTEGER | - | N | - | Version. |
| effective_at | TIMESTAMPTZ | IDX | N | - | Effective at. UTC instant. |


#### 10.2.51 point_events


Point events for customers and loyalty. Module: M13 Customers and loyalty. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| customer_id | UUID | FK→customers; IDX | N | - | Reference to customers in this merchant. |
| check_id | UUID | FK→checks; IDX | N | - | Reference to checks in this merchant. |
| points | INTEGER | - | N | - | Points. |
| event_type | TEXT | - | N | - | Event type. |
| event_key | TEXT | - | N | - | Event key. |
| rule_id | UUID | FK→loyalty_rules; IDX | N | - | Reference to loyalty rules in this merchant. |


#### 10.2.52 consents


Consents for customers and loyalty. Module: M13 Customers and loyalty. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| customer_id | UUID | FK→customers; IDX | N | - | Reference to customers in this merchant. |
| purpose | TEXT | - | N | - | Purpose. |
| channel | TEXT | - | N | - | Channel. |
| allowed | BOOLEAN | - | N | - | Allowed. |
| changed_at | TIMESTAMPTZ | IDX | N | - | Changed at. UTC instant. |
| recorded_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |


#### 10.2.53 channel_orders


Channel orders for pickup and delivery. Module: M14 Pickup and delivery. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| partner_code | TEXT | IDX | N | - | Partner code. |
| external_ref | TEXT | IDX | N | - | External ref. |
| promised_at | TIMESTAMPTZ | IDX | N | - | Promised at. UTC instant. |


#### 10.2.54 pickup_queue


Pickup queue for pickup and delivery. Module: M14 Pickup and delivery. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| public_code | TEXT | IDX | N | - | Public code. |
| ready_at | TIMESTAMPTZ | IDX | Y | - | Ready at. UTC instant. |
| collected_at | TIMESTAMPTZ | IDX | Y | - | Collected at. UTC instant. |


#### 10.2.55 dispatches


Dispatches for pickup and delivery. Module: M14 Pickup and delivery. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| order_id | UUID | FK→orders; IDX | N | - | Reference to orders in this merchant. |
| courier_ref | TEXT | IDX | N | - | Courier ref. |
| delivery_address | TEXT | - | N | - | Delivery address. |
| promised_at | TIMESTAMPTZ | IDX | N | - | Promised at. UTC instant. |
| proof_ref | TEXT | IDX | Y | - | Proof ref. |


#### 10.2.56 partner_settlements


Partner settlements for pickup and delivery. Module: M14 Pickup and delivery. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| channel_order_id | UUID | FK→channel_orders; IDX | N | - | Reference to channel orders in this merchant. |
| gross | NUMERIC(18,4) | - | N | - | Gross. In document currency. |
| fee | NUMERIC(18,4) | - | N | - | Fee. In document currency. |
| net | NUMERIC(18,4) | - | N | - | Net. In document currency. |
| currency | TEXT | - | N | - | Currency. |
| received | NUMERIC(18,4) | - | Y | - | Received. In document currency. |


#### 10.2.57 shifts


Shifts for shift close and accounting. Module: M15 Shift close and accounting. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| terminal_id | UUID | FK→terminals; IDX | N | - | Reference to terminals in this merchant. |
| cashier_id | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| opened_at | TIMESTAMPTZ | IDX | N | - | Opened at. UTC instant. |
| currency | TEXT | - | N | - | Currency. |
| float_amount | NUMERIC(18,4) | - | N | - | Float amount. In document currency. |
| business_date | DATE | - | N | - | Business date. |


#### 10.2.58 cash_entries


Cash entries for shift close and accounting. Module: M15 Shift close and accounting. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| shift_id | UUID | FK→shifts; IDX | N | - | Reference to shifts in this merchant. |
| tender_id | UUID | FK→tenders; IDX | Y | - | Reference to tenders in this merchant. |
| signed_amount | NUMERIC(18,4) | - | N | - | Signed amount. In document currency. |
| reason_code | TEXT | IDX | N | - | Reason code. |
| event_ref | TEXT | IDX | N | - | Event ref. |


#### 10.2.59 closings


Closings for shift close and accounting. Module: M15 Shift close and accounting. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| shift_id | UUID | FK→shifts; IDX | N | - | Reference to shifts in this merchant. |
| expected | NUMERIC(18,4) | - | N | - | Expected. In document currency. |
| counted | NUMERIC(18,4) | - | N | - | Counted. In document currency. |
| difference | NUMERIC(18,4) | - | N | - | Difference. In document currency. |
| reviewed_by | UUID | FK→users; IDX | Y | - | Reference to users in this merchant. |


#### 10.2.60 journals


Journals for shift close and accounting. Module: M15 Shift close and accounting. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| event_ref | TEXT | IDX | N | - | Event ref. |
| account_code | TEXT | IDX | N | - | Account code. |
| debit | NUMERIC(18,4) | - | N | - | Debit. In document currency. |
| credit | NUMERIC(18,4) | - | N | - | Credit. In document currency. |
| currency | TEXT | - | N | - | Currency. |
| posting_date | DATE | - | N | - | Posting date. |


#### 10.2.61 report_runs


Report runs for reporting and audit. Module: M16 Reporting and audit. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| requested_by | UUID | FK→users; IDX | N | - | Reference to users in this merchant. |
| report_code | TEXT | IDX | N | - | Report code. |
| filters | JSONB | - | N | - | Filters. |
| cutoff_at | TIMESTAMPTZ | IDX | N | - | Cutoff at. UTC instant. |


#### 10.2.62 audit_events


Audit events for reporting and audit. Module: M16 Reporting and audit. Kind: ledger.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "ledger": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; immutable event. |
| actor_ref | TEXT | IDX | N | - | Actor ref. |
| action_code | TEXT | IDX | N | - | Action code. |
| source_ref | TEXT | IDX | N | - | Source ref. |
| occurred_at | TIMESTAMPTZ | IDX | N | - | Occurred at. UTC instant. |
| before_after | JSONB | - | N | - | Before after. |


#### 10.2.63 imports


Imports for reporting and audit. Module: M16 Reporting and audit. Kind: doc. Status transitions: Appendix H.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "doc": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version, doc_no and status. |
| source_digest | TEXT | - | N | - | Source digest. |
| batch_type | TEXT | - | N | - | Batch type. |
| row_count | INTEGER | - | N | - | Row count. |
| errors | INTEGER | - | N | - | Errors. |


#### 10.2.64 device_jobs


Device jobs for reporting and audit. Module: M16 Reporting and audit. Kind: master.

| Column Name | Data Type | Key / Index | Nullable | Default | Description and Constraints |
|---|---|---|---|---|---|
| (standard columns) | per Section 10.1 | PK / FK / RLS | N | — | Kind "master": UUID id, tenant_id, created_at, created_by, outlet scope as applicable; updated_at, updated_by, row_version. |
| terminal_id | UUID | FK→terminals; IDX | Y | - | Reference to terminals in this merchant. |
| station_id | UUID | FK→stations; IDX | Y | - | Reference to stations in this merchant. |
| source_ref | TEXT | IDX | N | - | Source ref. |
| job_type | TEXT | - | N | - | Job type. |
| operation_key | TEXT | - | N | - | Operation key. |
| outcome | TEXT | - | N | - | Outcome. |
| attempt_count | INTEGER | - | N | - | Attempt count. |
| acknowledged_at | TIMESTAMPTZ | IDX | Y | - | Acknowledged at. UTC instant. |


### 10.3 Constraints and indexes

Enforce unique active sessions by table, active shifts by terminal and currency, ticket keys by order, station and revision, provider keys by merchant and provider event, and stock issues by preparation attempt, component and lot. Use a unique event key for receipt issuance and loyalty awards. Maintain indexes for station and work state, outlet and trading day, pickup code and service date, ingredient and lot expiry, and provider reference.

### 10.3.1 Quantity conservation

For an active order line, the quantity allocated to leaf checks plus any remaining allocation must equal the current billable quantity. A split parent contributes zero incremental revenue. A remake has a separate production reference and can have zero guest charge. A menu substitution changes effective ingredients before lot allocation. A reversal always references its original issue.

### 10.4 Transaction boundaries

On submit, lock the order version, validate selected options, freeze the route and recipe, create a unique ticket revision and enqueue its device job in one commit. A background worker may retry delivery using the same logical key.
At first preparation start, lock eligible lot balances in stable ingredient and lot order. Resolve substitutions first and additions second. Apply all component issues or keep the item pending as an exception. An authorized substitute or recount may resolve a shortage. The customer charge cannot silently change.
When a payment arrives, lock the check, verify remaining balance, append tender evidence and post any applicable cash movement. Final settlement triggers one receipt and eligible points. A captured amount from a stale checkout remains visible in the exception queue. A receipt print timeout does not reopen a check.

## 11. Entity Relationship Diagram (ERD)


The ERDs are generated from the foreign keys of the data dictionary, so cardinalities always match Section 10.2: `||--o{` mandatory parent with zero or more children; `|o--o{` optional parent; `||--|{` header with one or more lines. Standard ownership references (tenant, branch, created_by) are omitted from the drawings for legibility. The first diagram is a conceptual overview of core entities; the following diagrams cover each functional area.

### 11.1 Conceptual Overview


[View diagram — Conceptual ERD of core entities](#oerd_core--conceptual-erd-of-core-entities)


### 11.2 Outlet administration


[View diagram — ERD — Outlet administration](#oerd_02--erd--outlet-administration)


### 11.3 Menu and modifiers


[View diagram — ERD — Menu and modifiers](#oerd_03--erd--menu-and-modifiers)


### 11.4 Prices, deals and charges


[View diagram — ERD — Prices, deals and charges](#oerd_04--erd--prices-deals-and-charges)

Tables in this area without foreign-key relationships to other tables of the area (they relate only through standard ownership columns such as tenant_id or created_by): `offers`.

### 11.5 Tables and guest service


[View diagram — ERD — Tables and guest service](#oerd_05--erd--tables-and-guest-service)


### 11.6 Order entry and fulfillment


[View diagram — ERD — Order entry and fulfillment](#oerd_06--erd--order-entry-and-fulfillment)


### 11.7 Kitchen and barista display


[View diagram — ERD — Kitchen and barista display](#oerd_07--erd--kitchen-and-barista-display)


### 11.8 Checks, splitting and receipts


[View diagram — ERD — Checks, splitting and receipts](#oerd_08--erd--checks-splitting-and-receipts)


### 11.9 Payments and refunds


[View diagram — ERD — Payments and refunds](#oerd_09--erd--payments-and-refunds)


### 11.10 Recipes and batch preparation


[View diagram — ERD — Recipes and batch preparation](#oerd_10--erd--recipes-and-batch-preparation)


### 11.11 Ingredients and outlet stock


[View diagram — ERD — Ingredients and outlet stock](#oerd_11--erd--ingredients-and-outlet-stock)


### 11.12 Purchasing and branch transfers


[View diagram — ERD — Purchasing and branch transfers](#oerd_12--erd--purchasing-and-branch-transfers)


### 11.13 Waste and stock counts


[View diagram — ERD — Waste and stock counts](#oerd_13--erd--waste-and-stock-counts)


### 11.14 Customers and loyalty


[View diagram — ERD — Customers and loyalty](#oerd_14--erd--customers-and-loyalty)


### 11.15 Pickup and delivery


[View diagram — ERD — Pickup and delivery](#oerd_15--erd--pickup-and-delivery)


### 11.16 Shift close and accounting


[View diagram — ERD — Shift close and accounting](#oerd_16--erd--shift-close-and-accounting)

Tables in this area without foreign-key relationships to other tables of the area (they relate only through standard ownership columns such as tenant_id or created_by): `journals`.

### 11.17 Reporting and audit


[View diagram — ERD — Reporting and audit](#oerd_17--erd--reporting-and-audit)

Tables in this area without foreign-key relationships to other tables of the area (they relate only through standard ownership columns such as tenant_id or created_by): `audit_events`, `imports`.

## 12. System Architecture



[View diagram — Three-tier architecture with modular monolith backend](#othree_tier--three-tier-architecture-with-modular-monolith-backend)


### 12.1 Guest service and production

Next.js, TypeScript, Tailwind CSS and shadcn/ui provide fast menu selection, a floor view, kitchen and bar queues, and the management back office. A public pickup view subscribes only to sanitized pickup codes. The POS shows payment, preparation and handoff as separate states.

### 12.2 Application boundary

FastAPI and Pydantic validate commands and SQLAlchemy 2 transactions apply tenant and outlet context. PostgreSQL enforces row-level security and transactional uniqueness. Separate services own correct pricing, order revision, station dispatch, recipe issue and settlement decisions in a modular monolith.

### 12.3 Durable delivery

Use a database outbox with stable source keys, per-destination acknowledgment and a retry count. Redis accelerates the menu and work queues. On reconnect the client reloads current state and resumes from the last acknowledged sequence. MinIO or S3-compatible private storage holds receipts and controlled exports.

### 12.4 Failure behavior

The API may recover a committed sale from the original operation key. Reconciliation queries the PSP using the original merchant reference. A printer fallback retains the station ticket identity and prints a duplicate marker on requested reprints. Human reconciliation records any manually prepared items before resending.

### 12.5 Deployment

Docker Compose supports an on-premises pilot. A cloud deployment isolates merchant data and delivery credentials. Expose only the approved gateway to terminals. Restrict the device bridge to its paired outlet. Exercise loss of kitchen display, WAN connectivity and receipt output before opening the first live shift.

[View diagram — Docker deployment architecture](#odeploy--docker-deployment-architecture)

**Authentication flow.** The sequence below shows login, MFA and token use; see the identity and access requirements in Section 7 and Section 19.

[View diagram — Authentication and token sequence](#oauth--authentication-and-token-sequence)

The transaction below shows how a sale can be settled before preparation while preserving independent production and stock evidence.

[View diagram — Posting](#oposting--posting)


## 13. System Workflows


This section specifies 15 end-to-end business workflows. Each workflow lists actors, preconditions, trigger, main and alternative flows, exceptions, document statuses, approval gates, database changes, accounting impact, related functional requirements, audit requirements and acceptance criteria. Diagrams are provided for the critical workflows; document state machines are in Appendix H.

### 13.1 WF-01 Counter order to shift close


| Element | Specification |
|---|---|
| Actors | Cashier, barista, cook, expediter, finance |
| Preconditions | PP01 has an open USD till, published menu and available stock |
| Trigger | A guest orders two large iced lattes and a sandwich |
| Main flow | (1) Enter one extra shot and a no-ice note on the first drink (2) Apply the two-drink promotion (3) Collect USD 4 cash and verify USD 6 QR (4) Release separate bar and kitchen tickets (5) Post each recipe on actual preparation start (6) Check both stations and announce A017 (7) Record collection and reconcile the shift |
| Alternative flows | (A1) For dine-in, accept post-service payment under the approved channel policy |
| Exceptions | (E1) A late QR response enters reconciliation before staff request another payment |
| Document statuses | orders: open → submitted → fulfilled → closed; open → cancelled; submitted → cancelled; checks: open → partially_paid → settled; open → settled; open → split → closed; tenders: pending → verified → applied; pending → failed; pending → uncertain; uncertain → verified; tickets: queued → acknowledged → preparing → ready → handed_over; queued → cancelled |
| Approval gates | A late QR response enters reconciliation before staff request another payment |
| Database changes | orders, checks, tenders, tickets, usage_events, handoffs, closings |
| Operational and financial effect | One USD 10 check, USD 4 drawer impact, two station tickets and 45 g coffee usage |
| Related functional requirements | FR-035, FR-041, FR-044, FR-047, FR-054, FR-055, FR-063, FR-065, FR-079, FR-125 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | One USD 10 check, USD 4 drawer impact, two station tickets and 45 g coffee usage. A late QR response enters reconciliation before staff request another payment. |


### 13.2 WF-02 Publish a menu revision


| Element | Specification |
|---|---|
| Actors | Menu manager, chef |
| Preconditions | Active ingredients, recipe versions and station routing exist |
| Trigger | The outlet launches a large latte |
| Main flow | (1) Define size and price (2) Select milk choices and extra shot (3) Link station and component deltas (4) Test channel availability (5) Publish a dated revision |
| Alternative flows | (A1) Schedule a future promotion separately |
| Exceptions | (E1) An orphan recipe or unavailable station blocks activation unless an approved fallback exists |
| Document statuses | Append a dated event and reconcile the source balance. |
| Approval gates | An orphan recipe or unavailable station blocks activation unless an approved fallback exists |
| Database changes | menu_items, variants, modifier_groups, options, recipes |
| Operational and financial effect | Historical receipts and sent orders retain their agreed versions |
| Related functional requirements | FR-009, FR-011, FR-013, FR-015, FR-018, FR-073 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | Historical receipts and sent orders retain their agreed versions. An orphan recipe or unavailable station blocks activation unless an approved fallback exists. |


### 13.3 WF-03 Dine-in rounds and table transfer


| Element | Specification |
|---|---|
| Actors | Server, cashier |
| Preconditions | T04 is available and a server is assigned |
| Trigger | A party opens a table and orders in two rounds |
| Main flow | (1) Open T04 for three guests (2) Send the first round (3) Move the party to free T08 (4) Add one dessert (5) Submit only the dessert (6) Settle outstanding checks and release T08 |
| Alternative flows | (A1) Merge two compatible unpaid sessions after review |
| Exceptions | (E1) An occupied target or stale table version leaves the original session intact |
| Document statuses | table_sessions: open → settled → closed; open → merged; orders: open → submitted → fulfilled → closed; open → cancelled; submitted → cancelled; checks: open → partially_paid → settled; open → settled; open → split → closed |
| Approval gates | An occupied target or stale table version leaves the original session intact |
| Database changes | dining_tables, table_sessions, orders, order_lines, checks |
| Operational and financial effect | No duplicate station ticket or additional charge arises from a move |
| Related functional requirements | FR-029, FR-031, FR-035, FR-037, FR-055, FR-063 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | No duplicate station ticket or additional charge arises from a move. An occupied target or stale table version leaves the original session intact. |


### 13.4 WF-04 Adjust a sent item


| Element | Specification |
|---|---|
| Actors | Server, station operator, supervisor |
| Preconditions | The bar has acknowledged a drink line |
| Trigger | Guest changes the milk selection |
| Main flow | (1) Read latest ticket state (2) Identify affected revision (3) Send linked amendment (4) Await bar acknowledgment (5) Reprice any approved difference (6) Update readiness |
| Alternative flows | (A1) Before preparation, replace the pending instruction without issuing ingredients |
| Exceptions | (E1) After preparation starts, require a disposition and any authorized replacement |
| Document statuses | Append a dated event and reconcile the source balance. |
| Approval gates | After preparation starts, require a disposition and any authorized replacement |
| Database changes | order_lines, line_options, ticket_items, remakes |
| Operational and financial effect | No original consumption is silently reversed; a new preparation has its own issue key |
| Related functional requirements | FR-037, FR-039, FR-049, FR-051 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | No original consumption is silently reversed; a new preparation has its own issue key. After preparation starts, require a disposition and any authorized replacement. |


### 13.5 WF-05 Coordinate drink and food pickup


| Element | Specification |
|---|---|
| Actors | Barista, cook, expediter |
| Preconditions | Two active station tickets share one order |
| Trigger | The bar finishes first |
| Main flow | (1) Mark both drinks ready (2) Show one station outstanding (3) Wait for sandwich completion (4) Verify all active quantities (5) Announce A017 (6) Confirm collection |
| Alternative flows | (A1) Permit an explicitly recorded partial handoff if authorized |
| Exceptions | (E1) Cancel a pending announcement if a missing item is reopened |
| Document statuses | tickets: queued → acknowledged → preparing → ready → handed_over; queued → cancelled |
| Approval gates | Cancel a pending announcement if a missing item is reopened |
| Database changes | tickets, ticket_items, pickup_queue, handoffs |
| Operational and financial effect | One order can have several production tickets but one final handoff |
| Related functional requirements | FR-041, FR-044, FR-047, FR-049, FR-054, FR-115 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | One order can have several production tickets but one final handoff. Cancel a pending announcement if a missing item is reopened. |


### 13.6 WF-06 Split a dine-in check


| Element | Specification |
|---|---|
| Actors | Server, cashier |
| Preconditions | Three guests share a USD 10 balance |
| Trigger | The party requests equal portions |
| Main flow | (1) Lock source allocations (2) Allocate USD 3.33, 3.33 and 3.34 (3) Settle each child separately (4) Reconcile child totals (5) Close the source and table |
| Alternative flows | (A1) Split by item or seat when requested |
| Exceptions | (E1) A paid child cannot be mutated and duplicate allocations are rejected |
| Document statuses | tenders: pending → verified → applied; pending → failed; pending → uncertain; uncertain → verified |
| Approval gates | A paid child cannot be mutated and duplicate allocations are rejected |
| Database changes | seat_allocations, check_lines, splits, tenders, receipts |
| Operational and financial effect | Three child receipts total USD 10 without duplicate sales or points |
| Related functional requirements | FR-033, FR-057, FR-059, FR-061, FR-064, FR-065 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | Three child receipts total USD 10 without duplicate sales or points. A paid child cannot be mutated and duplicate allocations are rejected. |


### 13.7 WF-07 Recover a delayed QR payment


| Element | Specification |
|---|---|
| Actors | Cashier, finance officer |
| Preconditions | A USD 6 payment has an unresolved provider reference |
| Trigger | The checkout browser times out |
| Main flow | (1) Keep the intent pending (2) Query the original reference (3) Verify merchant, currency and amount (4) Deduplicate the provider event (5) Apply to an open authorized check or flag the capture (6) Retrieve the receipt |
| Alternative flows | (A1) Allow another tender only after the old attempt has a known disposition |
| Exceptions | (E1) A callback received after closure goes into an unapplied-funds case |
| Document statuses | tenders: pending → verified → applied; pending → failed; pending → uncertain; uncertain → verified; checks: open → partially_paid → settled; open → settled; open → split → closed |
| Approval gates | A callback received after closure goes into an unapplied-funds case |
| Database changes | payment_events, tenders, checks, receipts |
| Operational and financial effect | At most USD 6 is applied once to the source balance |
| Related functional requirements | FR-055, FR-061, FR-063, FR-065, FR-067 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | At most USD 6 is applied once to the source balance. A callback received after closure goes into an unapplied-funds case. |


### 13.8 WF-08 Void or remake a drink


| Element | Specification |
|---|---|
| Actors | Supervisor, barista |
| Preconditions | The order has an active station item |
| Trigger | The barista reports a preparation error |
| Main flow | (1) Inspect whether work started (2) Record reason and supervisor decision (3) Link waste to the original preparation (4) Fire the replacement once (5) Reconcile guest balance and production cost |
| Alternative flows | (A1) An untouched cancelled line has zero ingredient issue |
| Exceptions | (E1) A discarded prepared drink cannot generate a second consumption for the same beans |
| Document statuses | Append a dated event and reconcile the source balance. |
| Approval gates | A discarded prepared drink cannot generate a second consumption for the same beans |
| Database changes | ticket_items, remakes, waste, usage_events |
| Operational and financial effect | Two prepared regular lattes use 36 g, while a free remake leaves one guest charge |
| Related functional requirements | FR-049, FR-051, FR-079, FR-097 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | Two prepared regular lattes use 36 g, while a free remake leaves one guest charge. A discarded prepared drink cannot generate a second consumption for the same beans. |


### 13.9 WF-09 Receive and transfer ingredients


| Element | Specification |
|---|---|
| Actors | Buyer, receiver, stock controller |
| Preconditions | An approved purchase specifies two 1 kg coffee bags |
| Trigger | The delivery note arrives |
| Main flow | (1) Match purchase and delivery reference (2) Record accepted units and lot dates (3) Normalize to grams (4) Post receipt and cost (5) Dispatch 1000 g to another outlet (6) Accept destination quantity |
| Alternative flows | (A1) Receive a partial quantity and retain the order balance |
| Exceptions | (E1) A 950 g receipt against 1000 g sent leaves 50 g under investigation |
| Document statuses | purchase_orders: draft → submitted → approved → received → closed; goods_receipts: draft → posted → reversed; transfers: draft → dispatched → received; dispatched → disputed; disputed → received |
| Approval gates | A 950 g receipt against 1000 g sent leaves 50 g under investigation |
| Database changes | purchase_orders, goods_receipts, lots, transfers |
| Operational and financial effect | USD 24 received for 2000 g, with network quantity preserved during transit |
| Related functional requirements | FR-083, FR-091, FR-093, FR-095 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | USD 24 received for 2000 g, with network quantity preserved during transit. A 950 g receipt against 1000 g sent leaves 50 g under investigation. |


### 13.10 WF-10 Prepare a batch of syrup


| Element | Specification |
|---|---|
| Actors | Chef, stock controller |
| Preconditions | An approved batch recipe and eligible source lots exist |
| Trigger | The team records actual batch yield |
| Main flow | (1) Lock input lots (2) Record actual input costs (3) Measure usable output (4) Create the prepared lot (5) Issue inputs and receive output together (6) Use the output lot in drink recipes |
| Alternative flows | (A1) Record a variance from planned yield with reason |
| Exceptions | (E1) Zero output cannot create a sellable batch or a division by zero |
| Document statuses | prep_batches: draft → posted → reversed |
| Approval gates | Zero output cannot create a sellable batch or a division by zero |
| Database changes | recipes, components, prep_batches, movements |
| Operational and financial effect | USD 4.50 divided by 900 ml yields USD 0.005 per ml |
| Related functional requirements | FR-073, FR-075, FR-077, FR-085 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | USD 4.50 divided by 900 ml yields USD 0.005 per ml. Zero output cannot create a sellable batch or a division by zero. |


### 13.11 WF-11 Count and reconcile the bar


| Element | Specification |
|---|---|
| Actors | Stock controller, supervisor |
| Preconditions | The bar has 1955 g of coffee according to stock history |
| Trigger | An end-of-day blind count starts |
| Main flow | (1) Freeze the location (2) Enter 1945 g (3) Compare with the cutoff balance (4) Request independent recount (5) Approve a minus 10 g correction (6) Post and release the location |
| Alternative flows | (A1) Reconcile intervening movements explicitly for an open-area count |
| Exceptions | (E1) An observer cannot approve their own shortage |
| Document statuses | counts: planned → frozen → counted → reviewed → closed; adjustments: requested → approved → posted |
| Approval gates | An observer cannot approve their own shortage |
| Database changes | counts, count_lines, adjustments, movements |
| Operational and financial effect | 1945 g on hand after one approved correction |
| Related functional requirements | FR-085, FR-099, FR-101, FR-103 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | 1945 g on hand after one approved correction. An observer cannot approve their own shortage. |


### 13.12 WF-12 Refund a loyalty purchase


| Element | Specification |
|---|---|
| Actors | Cashier, supervisor, finance |
| Preconditions | A member earned ten points on USD 10 eligible spend |
| Trigger | An approved USD 4 partial refund is requested |
| Main flow | (1) Select the original paid items (2) Verify refundable balance (3) Obtain approval (4) Submit the original tender reference (5) Confirm provider result (6) Post the credit and reverse eligible points |
| Alternative flows | (A1) Keep unresolved refunds in the provider inquiry queue |
| Exceptions | (E1) A financial refund alone cannot return prepared ingredients to stock |
| Document statuses | refunds: requested → approved → submitted → confirmed; submitted → uncertain; uncertain → confirmed; tenders: pending → verified → applied; pending → failed; pending → uncertain; uncertain → verified |
| Approval gates | A financial refund alone cannot return prepared ingredients to stock |
| Database changes | refunds, point_events, tenders, receipts |
| Operational and financial effect | USD 6 retained and six fixture points remain |
| Related functional requirements | FR-061, FR-065, FR-069, FR-109 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | USD 6 retained and six fixture points remain. A financial refund alone cannot return prepared ingredients to stock. |


### 13.13 WF-13 Fulfill a delivery order


| Element | Specification |
|---|---|
| Actors | Server, kitchen, courier coordinator, finance |
| Preconditions | A configured partner sends a unique order |
| Trigger | EXT17 arrives with mapped item and option codes |
| Main flow | (1) Validate channel menu and promise (2) Accept once (3) Release station tasks (4) Confirm pickup with courier (5) Record delivery evidence (6) Match platform remittance |
| Alternative flows | (A1) Review unmapped orders before acceptance |
| Exceptions | (E1) A repeated partner reference returns its existing order without refiring |
| Document statuses | tickets: queued → acknowledged → preparing → ready → handed_over; queued → cancelled; dispatches: ready → dispatched → delivered |
| Approval gates | A repeated partner reference returns its existing order without refiring |
| Database changes | channel_orders, tickets, dispatches, partner_settlements |
| Operational and financial effect | USD 20 sale less USD 3 platform fee produces USD 17 expected cash clearing |
| Related functional requirements | FR-044, FR-047, FR-054, FR-113, FR-117, FR-119 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | USD 20 sale less USD 3 platform fee produces USD 17 expected cash clearing. A repeated partner reference returns its existing order without refiring. |


### 13.14 WF-14 Close a trading day


| Element | Specification |
|---|---|
| Actors | Cashier, supervisor, finance officer |
| Preconditions | Open orders and pending payments are listed by register |
| Trigger | The outgoing team requests close |
| Main flow | (1) Resolve or transfer open checks (2) Freeze drawer movement (3) Count cash by currency (4) Compare expected cash (5) Investigate shortage (6) Approve close and export events |
| Alternative flows | (A1) Pass an active table to an authorized next shift with a recorded handoff |
| Exceptions | (E1) An unresolved variance prevents unreviewed close |
| Document statuses | shifts: open → counted → closed |
| Approval gates | An unresolved variance prevents unreviewed close |
| Database changes | shifts, cash_entries, closings, journals |
| Operational and financial effect | USD 50 opening plus USD 4 receipt less USD 2 payout gives USD 52 expected; USD 51 counted leaves a USD 1 shortage |
| Related functional requirements | FR-121, FR-123, FR-125, FR-127 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | USD 50 opening plus USD 4 receipt less USD 2 payout gives USD 52 expected; USD 51 counted leaves a USD 1 shortage. An unresolved variance prevents unreviewed close. |


### 13.15 WF-15 Recover a station outage


| Element | Specification |
|---|---|
| Actors | Expediter, station operator, supervisor |
| Preconditions | A kitchen display has stopped acknowledging new work |
| Trigger | An order reaches the affected station |
| Main flow | (1) Retain the original send key (2) Try the assigned fallback printer (3) Verify physical receipt (4) Record manual acknowledgment (5) Reconcile outstanding revisions when the display reconnects |
| Alternative flows | (A1) A supervisor can move the same job to another approved printer |
| Exceptions | (E1) A device retry cannot create a second prep start or meal |
| Document statuses | tickets: queued → acknowledged → preparing → ready → handed_over; queued → cancelled |
| Approval gates | A device retry cannot create a second prep start or meal |
| Database changes | stations, tickets, device_jobs, usage_events |
| Operational and financial effect | One logical order item, one actual production start and one ingredient issue |
| Related functional requirements | FR-044, FR-045, FR-047, FR-054, FR-079, FR-135 |
| Audit requirements | Retain the source document, branch, user, decision time and operation key for each transition. |
| Acceptance criteria | One logical order item, one actual production start and one ingredient issue. A device retry cannot create a second prep start or meal. |


## 14. User Interface Requirements


The localized application uses Next.js, TypeScript, Tailwind CSS and shadcn/ui. Every screen in this section maps to authorized backend endpoints (Section 14.4); controls for actions the user is not permitted to perform are hidden, and the backend enforces the same permissions.

### 14.1 Navigation and interaction

Keep outlet, active employee, service mode, table or pickup number and running total visible while taking an order. Indicate unresolved required choices before submission. Show the next action by state, including Send round, Start, Ready, Collect and Settle. A financial success message must be distinct from a production-ready message. Each station line displays its exact size, substitutions, notes, elapsed time and amendment marker.
- **Outlet administration > Outlets**: Outlet administration > Outlets (UI-IAM-01)
- **Outlet administration > Terminals**: Outlet administration > Terminals (UI-IAM-02)
- **Outlet administration > Users**: Outlet administration > Users (UI-IAM-03)
- **Outlet administration > Grants**: Outlet administration > Grants (UI-IAM-04)
- **Menu and modifiers > Menu items**: Menu and modifiers > Menu items (UI-MNU-01)
- **Menu and modifiers > Variants**: Menu and modifiers > Variants (UI-MNU-02)
- **Menu and modifiers > Modifier groups**: Menu and modifiers > Modifier groups (UI-MNU-03)
- **Menu and modifiers > Options**: Menu and modifiers > Options (UI-MNU-04)
- **Prices, deals and charges > Price books**: Prices, deals and charges > Price books (UI-PRC-01)
- **Prices, deals and charges > Offers**: Prices, deals and charges > Offers (UI-PRC-02)
- **Prices, deals and charges > Charges**: Prices, deals and charges > Charges (UI-PRC-03)
- **Prices, deals and charges > Overrides**: Prices, deals and charges > Overrides (UI-PRC-04)
- **Tables and guest service > Areas**: Tables and guest service > Areas (UI-FLR-01)
- **Tables and guest service > Dining tables**: Tables and guest service > Dining tables (UI-FLR-02)
- **Tables and guest service > Table sessions**: Tables and guest service > Table sessions (UI-FLR-03)
- **Tables and guest service > Seat allocations**: Tables and guest service > Seat allocations (UI-FLR-04)
- **Order entry and fulfillment > Orders**: Order entry and fulfillment > Orders (UI-ORD-01)
- **Order entry and fulfillment > Order lines**: Order entry and fulfillment > Order lines (UI-ORD-02)
- **Order entry and fulfillment > Line options**: Order entry and fulfillment > Line options (UI-ORD-03)
- **Order entry and fulfillment > Handoffs**: Order entry and fulfillment > Handoffs (UI-ORD-04)
- **Kitchen and barista display > Stations**: Kitchen and barista display > Stations (UI-KDS-01)
- **Kitchen and barista display > Tickets**: Kitchen and barista display > Tickets (UI-KDS-02)
- **Kitchen and barista display > Ticket items**: Kitchen and barista display > Ticket items (UI-KDS-03)
- **Kitchen and barista display > Remakes**: Kitchen and barista display > Remakes (UI-KDS-04)
- **Checks, splitting and receipts > Checks**: Checks, splitting and receipts > Checks (UI-BIL-01)
- **Checks, splitting and receipts > Check lines**: Checks, splitting and receipts > Check lines (UI-BIL-02)
- **Checks, splitting and receipts > Splits**: Checks, splitting and receipts > Splits (UI-BIL-03)
- **Checks, splitting and receipts > Receipts**: Checks, splitting and receipts > Receipts (UI-BIL-04)
- **Payments and refunds > Tenders**: Payments and refunds > Tenders (UI-PAY-01)
- **Payments and refunds > Payment events**: Payments and refunds > Payment events (UI-PAY-02)
- **Payments and refunds > Refunds**: Payments and refunds > Refunds (UI-PAY-03)
- **Payments and refunds > Fx rates**: Payments and refunds > Fx rates (UI-PAY-04)
- **Recipes and batch preparation > Recipes**: Recipes and batch preparation > Recipes (UI-REC-01)
- **Recipes and batch preparation > Components**: Recipes and batch preparation > Components (UI-REC-02)
- **Recipes and batch preparation > Prep batches**: Recipes and batch preparation > Prep batches (UI-REC-03)
- **Recipes and batch preparation > Usage events**: Recipes and batch preparation > Usage events (UI-REC-04)
- **Ingredients and outlet stock > Ingredients**: Ingredients and outlet stock > Ingredients (UI-INV-01)
- **Ingredients and outlet stock > Lots**: Ingredients and outlet stock > Lots (UI-INV-02)
- **Ingredients and outlet stock > Movements**: Ingredients and outlet stock > Movements (UI-INV-03)
- **Ingredients and outlet stock > Locations**: Ingredients and outlet stock > Locations (UI-INV-04)
- **Purchasing and branch transfers > Suppliers**: Purchasing and branch transfers > Suppliers (UI-PUR-01)
- **Purchasing and branch transfers > Purchase orders**: Purchasing and branch transfers > Purchase orders (UI-PUR-02)
- **Purchasing and branch transfers > Goods receipts**: Purchasing and branch transfers > Goods receipts (UI-PUR-03)
- **Purchasing and branch transfers > Transfers**: Purchasing and branch transfers > Transfers (UI-PUR-04)
- **Waste and stock counts > Waste**: Waste and stock counts > Waste (UI-CNT-01)
- **Waste and stock counts > Counts**: Waste and stock counts > Counts (UI-CNT-02)
- **Waste and stock counts > Count lines**: Waste and stock counts > Count lines (UI-CNT-03)
- **Waste and stock counts > Adjustments**: Waste and stock counts > Adjustments (UI-CNT-04)
- **Customers and loyalty > Customers**: Customers and loyalty > Customers (UI-CRM-01)
- **Customers and loyalty > Loyalty rules**: Customers and loyalty > Loyalty rules (UI-CRM-02)
- **Customers and loyalty > Point events**: Customers and loyalty > Point events (UI-CRM-03)
- **Customers and loyalty > Consents**: Customers and loyalty > Consents (UI-CRM-04)
- **Pickup and delivery > Channel orders**: Pickup and delivery > Channel orders (UI-DLV-01)
- **Pickup and delivery > Pickup queue**: Pickup and delivery > Pickup queue (UI-DLV-02)
- **Pickup and delivery > Dispatches**: Pickup and delivery > Dispatches (UI-DLV-03)
- **Pickup and delivery > Partner settlements**: Pickup and delivery > Partner settlements (UI-DLV-04)
- **Shift close and accounting > Shifts**: Shift close and accounting > Shifts (UI-FIN-01)
- **Shift close and accounting > Cash entries**: Shift close and accounting > Cash entries (UI-FIN-02)
- **Shift close and accounting > Closings**: Shift close and accounting > Closings (UI-FIN-03)
- **Shift close and accounting > Journals**: Shift close and accounting > Journals (UI-FIN-04)
- **Reporting and audit > Report runs**: Reporting and audit > Report runs (UI-RPT-01)
- **Reporting and audit > Audit events**: Reporting and audit > Audit events (UI-RPT-02)
- **Reporting and audit > Imports**: Reporting and audit > Imports (UI-RPT-03)
- **Reporting and audit > Device jobs**: Reporting and audit > Device jobs (UI-RPT-04)
- **Order entry and fulfillment > Quick sale**: Order entry and fulfillment > Quick sale (UI-ORD-05)
- **Kitchen and barista display > Expediter view**: Kitchen and barista display > Expediter view (UI-KDS-05)
- **Checks, splitting and receipts > Split and settle**: Checks, splitting and receipts > Split and settle (UI-BIL-05)
- **Shift close and accounting > Close register**: Shift close and accounting > Close register (UI-FIN-05)
- **Ingredients and outlet stock > Replenishment**: Ingredients and outlet stock > Replenishment (UI-INV-05)
 

[View diagram — Application navigation map (top-level sidebar groups)](#onav--application-navigation-map-top-level-sidebar-groups)

**Representative wireframes.** The wireframes below are low-fidelity layouts for key screens; final visual design follows the component library and ICT BMC branding.

**Wireframe — Menu editor (UI-MNU-01)**

| Field | Example |
|---|---|
| Item | Iced latte · Large |
| Recipe | LAT-L · Revision 3 |
| Production | Bar |
| Base price | USD 3.00 |
| **Primary action** | **Publish changes** |


**Wireframe — Dining room (UI-FLR-02)**

| Field | Example |
|---|---|
| Main room · T04 | 3 guests · Active |
| Terrace · T08 | Available |
| Current server | Chan Lina |
| Open check | USD 10.00 |
| **Primary action** | **Open check** |


**Wireframe — Counter order · A017 (UI-ORD-01)**

| Field | Example |
|---|---|
| 2 × Large iced latte | USD 6.00 |
| Extra shot · First latte | USD 0.50 |
| 1 × Sandwich | USD 4.50 |
| Before discount | USD 11.00 |
| **Primary action** | **Send to stations** |


**Wireframe — Bar queue · A017 (UI-KDS-02)**

| Field | Example |
|---|---|
| Large iced latte × 1 | Extra shot · No ice |
| Large iced latte × 1 | Standard |
| Sent at | 10:00 · Takeaway |
| Status | Awaiting start |
| **Primary action** | **Start drinks** |


**Wireframe — Kitchen queue · A017 (UI-KDS-03)**

| Field | Example |
|---|---|
| Sandwich × 1 | No onion |
| Channel | Takeaway |
| Started | 10:01 |
| Pickup | Counter · A017 |
| **Primary action** | **Mark ready** |


**Wireframe — Review check · A017 (UI-BIL-01)**

| Field | Example |
|---|---|
| Menu subtotal | USD 11.00 |
| Two-drink promotion | − USD 1.00 |
| Tax and service | USD 0.00 |
| Total due | USD 10.00 |
| **Primary action** | **Take payment** |


**Wireframe — Split tender · A017 (UI-PAY-01)**

| Field | Example |
|---|---|
| Cash applied | USD 4.00 |
| QR payment | USD 6.00 · Confirmed |
| Total applied | USD 10.00 |
| Remaining | USD 0.00 |
| **Primary action** | **Issue receipt** |


**Wireframe — Customer pickup board (UI-DLV-02)**

| Field | Example |
|---|---|
| A015 | Preparing |
| A016 | Preparing |
| A017 | Ready · Counter 1 |
| A018 | Preparing |
| **Primary action** | **Confirm collection** |


**Wireframe — Recipe · Large iced latte (UI-REC-01)**

| Field | Example |
|---|---|
| House espresso beans | 18 g |
| Milk | 180 ml |
| Extra shot option | + 9 g beans |
| Default yield | 1 drink |
| **Primary action** | **Review revision** |


**Wireframe — Receive a purchase (UI-PUR-03)**

| Field | Example |
|---|---|
| Delivery note | DN-017 |
| Coffee beans | 2 bags × 1 kg |
| Cost per bag | USD 12.00 |
| Accepted total | 2000 g · USD 24.00 |
| **Primary action** | **Post receipt** |


**Wireframe — Count review · Bar (UI-CNT-03)**

| Field | Example |
|---|---|
| Ingredient | Espresso beans |
| Expected | 1955 g |
| Observed | 1945 g |
| Variance | −10 g |
| **Primary action** | **Request recount** |


**Wireframe — Cash drawer · PP01 (UI-FIN-03)**

| Field | Example |
|---|---|
| Opening float | USD 50.00 |
| Cash sale less payout | USD 2.00 |
| Expected / Counted | USD 52.00 / 51.00 |
| Shortage | USD 1.00 |
| **Primary action** | **Request review** |


**Wireframe — Delivery handoff (UI-DLV-03)**

| Field | Example |
|---|---|
| Partner order | EXT17 |
| Kitchen status | Ready |
| Courier reference | C-04 |
| Promised time | 12:30 |
| **Primary action** | **Release to courier** |


### 14.2 Module-by-Module UI Specifications


#### 14.2.1 M01 Outlet administration


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-IAM-01 | Outlet administration > Outlets | /iam/outlets | Assign each outlet its own trading-day cutoff and time zone. | List and record detail. Show code, name, zone, trading cutoff, base currency. | Filter, Inspect, activate | iam.outlets: API-IAM-001–006 |
| UI-IAM-02 | Outlet administration > Terminals | /iam/terminals | Pair a register to one approved outlet. | List and record detail. Show outlet id, terminal code, printer profile, enabled. | Filter, Inspect, pair, revoke | iam.terminals: API-IAM-007–013 |
| UI-IAM-03 | Outlet administration > Users | /iam/users | Disable active staff sessions after account suspension. | List and record detail. Show login name, enabled, mfa enabled. | Filter, Inspect, disable | iam.users: API-IAM-014–019 |
| UI-IAM-04 | Outlet administration > Grants | /iam/grants | Restrict staff duties by active outlet and role. | List and record detail. Show user id, outlet id, role code, valid from, valid until. | Filter, Inspect, assign, revoke | iam.grants: API-IAM-020–026 |


#### 14.2.2 M02 Menu and modifiers


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-MNU-01 | Menu and modifiers > Menu items | /mnu/menu-items | Publish bilingual menu names and a preparation destination. | List and record detail. Show sku, category, label en, label km, station id, active. | Filter, Inspect, publish, retire | mnu.menu_items: API-MNU-001–007 |
| UI-MNU-02 | Menu and modifiers > Variants | /mnu/variants | Resolve the price and recipe for the selected size. | List and record detail. Show item id, size code, price, currency, barcode, available. | Filter, Inspect, activate | mnu.variants: API-MNU-008–013 |
| UI-MNU-03 | Menu and modifiers > Modifier groups | /mnu/modifier-groups | Enforce minimum and maximum option counts before sending. | List and record detail. Show item id, group name, min choices, max choices, sort order. | Filter, Inspect, publish | mnu.modifier_groups: API-MNU-014–019 |
| UI-MNU-04 | Menu and modifiers > Options | /mnu/options | Carry the charged option and its ingredient changes into preparation. | List and record detail. Show group id, option code, price delta, ingredient delta, active. | Filter, Inspect, activate | mnu.options: API-MNU-020–025 |


#### 14.2.3 M03 Prices, deals and charges


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-PRC-01 | Prices, deals and charges > Price books | /prc/price-books | Resolve a single effective price book by channel, outlet and time. | List and record detail. Show outlet id, channel, currency, valid from, valid until, priority. | Filter, Inspect, publish | prc.price_books: API-PRC-001–006 |
| UI-PRC-02 | Prices, deals and charges > Offers | /prc/offers | Apply one eligible offer to qualifying quantities under a declared stacking policy. | List and record detail. Show code, starts at, ends at, eligibility, amount, stacking code. | Filter, Inspect, activate, pause | prc.offers: API-PRC-007–013 |
| UI-PRC-03 | Prices, deals and charges > Charges | /prc/charges | Calculate service charges using the configured discounted base. | List and record detail. Show outlet id, charge type, basis, rate, tax mode. | Filter, Inspect, publish | prc.charges: API-PRC-014–019 |
| UI-PRC-04 | Prices, deals and charges > Overrides | /prc/overrides | Require independent approval above the cashier's discount ceiling. | List and record detail. Show line id, requested by, approved by, reason, amount. | Filter, Inspect, approve, reject | prc.overrides: API-PRC-020–026 |


#### 14.2.4 M04 Tables and guest service


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-FLR-01 | Tables and guest service > Areas | /flr/areas | Group tables by outlet and service area. | List and record detail. Show outlet id, name, display order. | Filter, Inspect, activate | flr.areas: API-FLR-001–006 |
| UI-FLR-02 | Tables and guest service > Dining tables | /flr/dining-tables | Serialize opening a table session across serving devices. | List and record detail. Show area id, label, seats, map position. | Filter, Inspect, seat, release | flr.dining_tables: API-FLR-007–013 |
| UI-FLR-03 | Tables and guest service > Table sessions | /flr/table-sessions | Transfer an open party without reissuing sent food. | List and record detail. Show table id, server id, guests, opened at, prior session id. | Filter, Inspect, move, merge | flr.table_sessions: API-FLR-014–020 |
| UI-FLR-04 | Tables and guest service > Seat allocations | /flr/seat-allocations | Assign individual items to guest seats for bill splitting. | List and record detail. Show session id, line id, seat no, quantity. | Filter, Inspect, assign | flr.seat_allocations: API-FLR-021–026 |


#### 14.2.5 M05 Order entry and fulfillment


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-ORD-01 | Order entry and fulfillment > Orders | /ord/orders | Support dine-in, takeaway and delivery with channel-specific required fields. | List and record detail. Show terminal id, session id, channel, pickup no, business date, customer id. | Filter, Inspect, open, submit, cancel | ord.orders: API-ORD-001–006 |
| UI-ORD-02 | Order entry and fulfillment > Order lines | /ord/order-lines | Snapshot price, route and requested preparation for each order line. | List and record detail. Show order id, variant id, quantity, unit price, recipe id, note. | Filter, Inspect, add, amend, void | ord.order_lines: API-ORD-007–012 |
| UI-ORD-03 | Order entry and fulfillment > Line options | /ord/line-options | Persist each option separately from free-text instructions. | List and record detail. Show line id, option id, quantity, price delta, preparation text. | Filter, Inspect, apply | ord.line_options: API-ORD-013–018 |
| UI-ORD-04 | Order entry and fulfillment > Handoffs | /ord/handoffs | Show completed and outstanding station items before handoff. | List and record detail. Show order id, actor id, handoff type, confirmed at, recipient ref, item refs. | Filter, Inspect, complete | ord.handoffs: API-ORD-019–024 |
| UI-ORD-05 | Order entry and fulfillment > Quick sale | /ord/workspace | Quick sale across linked records. | Outlet, employee, source document, amount or quantity, current state and authorized actions. | Review source, confirm action and reconcile result | ord.orders: API-ORD-001–006; ord.order_lines: API-ORD-007–012; mnu.options: API-MNU-020–025; bil.checks: API-BIL-001–007 |


#### 14.2.6 M06 Kitchen and barista display


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-KDS-01 | Kitchen and barista display > Stations | /kds/stations | Route drinks and hot food to distinct assigned preparation stations. | List and record detail. Show outlet id, name, device profile, fallback printer. | Filter, Inspect, activate | kds.stations: API-KDS-001–006 |
| UI-KDS-02 | Kitchen and barista display > Tickets | /kds/tickets | Deduplicate ticket dispatch by order, station and send revision. | List and record detail. Show station id, order id, send key, sent at, acknowledged at, started at. | Filter, Inspect, acknowledge, start, ready | kds.tickets: API-KDS-007–014 |
| UI-KDS-03 | Kitchen and barista display > Ticket items | /kds/ticket-items | Commit one preparation start and one ingredient issue per item revision. | List and record detail. Show ticket id, line id, line revision, quantity, state code, attempt key. | Filter, Inspect, start, finish, cancel | kds.ticket_items: API-KDS-015–020 |
| UI-KDS-04 | Kitchen and barista display > Remakes | /kds/remakes | Link a replacement to its original preparation item and reason. | List and record detail. Show ticket item id, reason, approved by, replacement id, requested by. | Filter, Inspect, authorize | kds.remakes: API-KDS-021–026 |
| UI-KDS-05 | Kitchen and barista display > Expediter view | /kds/workspace | Expediter view across linked records. | Outlet, employee, source document, amount or quantity, current state and authorized actions. | Review source, confirm action and reconcile result | kds.tickets: API-KDS-007–014; kds.ticket_items: API-KDS-015–020; ord.handoffs: API-ORD-019–024 |


#### 14.2.7 M07 Checks, splitting and receipts


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-BIL-01 | Checks, splitting and receipts > Checks | /bil/checks | Recalculate amounts from server-side line and pricing snapshots. | List and record detail. Show order id, currency, subtotal, discount, service, tax. | Filter, Inspect, calculate, close | bil.checks: API-BIL-001–007 |
| UI-BIL-02 | Checks, splitting and receipts > Check lines | /bil/check-lines | Allocate each ordered quantity once across active checks. | List and record detail. Show check id, line id, quantity, net, allocated discount. | Filter, Inspect, allocate | bil.check_lines: API-BIL-008–013 |
| UI-BIL-03 | Checks, splitting and receipts > Splits | /bil/splits | Split an open check by guest, selected item or amount. | List and record detail. Show source id, target id, split method, amount. | Filter, Inspect, commit, reverse | bil.splits: API-BIL-014–020 |
| UI-BIL-04 | Checks, splitting and receipts > Receipts | /bil/receipts | Generate one numbered final receipt for each settled check. | List and record detail. Show check id, receipt no, snapshot, locale, issued at, template version. | Filter, Inspect, issue, reprint | bil.receipts: API-BIL-021–027 |
| UI-BIL-05 | Checks, splitting and receipts > Split and settle | /bil/workspace | Split and settle across linked records. | Outlet, employee, source document, amount or quantity, current state and authorized actions. | Review source, confirm action and reconcile result | bil.splits: API-BIL-014–020; bil.check_lines: API-BIL-008–013; pay.tenders: API-PAY-001–007; bil.receipts: API-BIL-021–027 |


#### 14.2.8 M08 Payments and refunds


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-PAY-01 | Payments and refunds > Tenders | /pay/tenders | Settle a check using a combination of verified tenders. | List and record detail. Show check id, shift id, method, currency, received, applied. | Filter, Inspect, authorize, post | pay.tenders: API-PAY-001–007 |
| UI-PAY-02 | Payments and refunds > Payment events | /pay/payment-events | Authenticate provider events and match merchant, amount and currency. | List and record detail. Show tender id, provider ref, event key, amount, currency, outcome. | Filter, Inspect, ingest, reconcile | pay.payment_events: API-PAY-008–011 |
| UI-PAY-03 | Payments and refunds > Refunds | /pay/refunds | Cap approved refunds by the remaining captured amount. | List and record detail. Show tender id, requested by, approved by, amount, reason, operation key. | Filter, Inspect, approve, submit, reconcile | pay.refunds: API-PAY-012–019 |
| UI-PAY-04 | Payments and refunds > Fx rates | /pay/fx-rates | Snapshot the authorized conversion rate with each foreign tender. | List and record detail. Show from currency, to currency, rate, effective at. | Filter, Inspect, publish | pay.fx_rates: API-PAY-020–025 |


#### 14.2.9 M09 Recipes and batch preparation


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-REC-01 | Recipes and batch preparation > Recipes | /rec/recipes | Version recipes before changing their ingredient requirements. | List and record detail. Show variant id, revision, servings, valid from, yield unit. | Filter, Inspect, publish, retire | rec.recipes: API-REC-001–007 |
| UI-REC-02 | Recipes and batch preparation > Components | /rec/components | Convert each recipe component to the ingredient's base unit. | List and record detail. Show recipe id, ingredient id, quantity, unit code, loss factor. | Filter, Inspect, validate | rec.components: API-REC-008–013 |
| UI-REC-03 | Recipes and batch preparation > Prep batches | /rec/prep-batches | Consume source lots and create the actual prepared yield together. | List and record detail. Show recipe id, output lot id, planned yield, actual yield, total cost. | Filter, Inspect, post, reverse | rec.prep_batches: API-REC-014–020 |
| UI-REC-04 | Recipes and batch preparation > Usage events | /rec/usage-events | Apply the frozen recipe and selected substitutions at preparation start. | List and record detail. Show ticket item id, batch id, ingredient id, lot id, quantity, event key. | Filter, Inspect, post, reverse | rec.usage_events: API-REC-021–024 |


#### 14.2.10 M10 Ingredients and outlet stock


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-INV-01 | Ingredients and outlet stock > Ingredients | /inv/ingredients | Track each ingredient in its designated base unit and purchase pack size. | List and record detail. Show sku, name, base unit, reorder level, average cost, purchase pack. | Filter, Inspect, activate | inv.ingredients: API-INV-001–006 |
| UI-INV-02 | Ingredients and outlet stock > Lots | /inv/lots | Allocate eligible lots in earliest-expiry order with a stable tie-breaker. | List and record detail. Show ingredient id, location id, lot code, expiry, received at, state code. | Filter, Inspect, receive, quarantine | inv.lots: API-INV-007–013 |
| UI-INV-03 | Ingredients and outlet stock > Movements | /inv/movements | Append signed movements for receipts, usage, transfer, waste and approved adjustments. | List and record detail. Show lot id, signed qty, source ref, event type, occurred at, reversal id. | Filter, Inspect, reverse | inv.movements: API-INV-014–016 |
| UI-INV-04 | Ingredients and outlet stock > Locations | /inv/locations | Separate store, prep, quarantine and transit balances. | List and record detail. Show outlet id, location code, location type. | Filter, Inspect, activate | inv.locations: API-INV-017–022 |
| UI-INV-05 | Ingredients and outlet stock > Replenishment | /inv/workspace | Replenishment across linked records. | Outlet, employee, source document, amount or quantity, current state and authorized actions. | Review source, confirm action and reconcile result | inv.ingredients: API-INV-001–006; inv.lots: API-INV-007–013; pur.purchase_orders: API-PUR-008–015 |


#### 14.2.11 M11 Purchasing and branch transfers


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-PUR-01 | Purchasing and branch transfers > Suppliers | /pur/suppliers | Require an approved supplier for new purchase commitments. | List and record detail. Show supplier code, name, currency, approved. | Filter, Inspect, approve, suspend | pur.suppliers: API-PUR-001–007 |
| UI-PUR-02 | Purchasing and branch transfers > Purchase orders | /pur/purchase-orders | Authorize order quantities and prices before receiving. | List and record detail. Show supplier id, outlet id, expected at, ordered lines, currency. | Filter, Inspect, submit, approve, close | pur.purchase_orders: API-PUR-008–015 |
| UI-PUR-03 | Purchasing and branch transfers > Goods receipts | /pur/goods-receipts | Post received ingredients and cost by accepted quantity and pack conversion. | List and record detail. Show purchase id, supplier ref, accepted lines, total. | Filter, Inspect, post, reverse | pur.goods_receipts: API-PUR-016–022 |
| UI-PUR-04 | Purchasing and branch transfers > Transfers | /pur/transfers | Track stock between dispatch and destination acceptance. | List and record detail. Show from id, to id, dispatched by, received by, lines, received lines. | Filter, Inspect, dispatch, receive, dispute | pur.transfers: API-PUR-023–030 |


#### 14.2.12 M12 Waste and stock counts


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-CNT-01 | Waste and stock counts > Waste | /cnt/waste | Distinguish unissued stock waste from ingredients already consumed in preparation. | List and record detail. Show lot id, ticket item id, quantity, reason code, already issued. | Filter, Inspect, record, approve | cnt.waste: API-CNT-001–005 |
| UI-CNT-02 | Waste and stock counts > Counts | /cnt/counts | Preserve a count snapshot and isolate movements after its cutoff. | List and record detail. Show location id, cutoff at, counted by, scope code. | Filter, Inspect, freeze, close | cnt.counts: API-CNT-006–012 |
| UI-CNT-03 | Waste and stock counts > Count lines | /cnt/count-lines | Calculate variance as observed less expected in the base unit. | List and record detail. Show count id, ingredient id, counted qty, expected qty, pass no, observer id. | Filter, Inspect, record, recount | cnt.count_lines: API-CNT-013–017 |
| UI-CNT-04 | Waste and stock counts > Adjustments | /cnt/adjustments | Require independent authorization for a stock correction. | List and record detail. Show line id, requested by, approved by, delta, reason code, movement ref. | Filter, Inspect, approve, post | cnt.adjustments: API-CNT-018–024 |


#### 14.2.13 M13 Customers and loyalty


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-CRM-01 | Customers and loyalty > Customers | /crm/customers | Allow anonymous sales without forcing loyalty enrollment. | List and record detail. Show customer no, name, phone, locale, merged to. | Filter, Inspect, register, merge | crm.customers: API-CRM-001–005 |
| UI-CRM-02 | Customers and loyalty > Loyalty rules | /crm/loyalty-rules | Define eligible net spend and award rounding by program version. | List and record detail. Show points per unit, minimum spend, version, effective at. | Filter, Inspect, publish | crm.loyalty_rules: API-CRM-006–011 |
| UI-CRM-03 | Customers and loyalty > Point events | /crm/point-events | Record award and redemption events once per business reference. | List and record detail. Show customer id, check id, points, event type, event key, rule id. | Filter, Inspect, award, redeem, reverse | crm.point_events: API-CRM-012–016 |
| UI-CRM-04 | Customers and loyalty > Consents | /crm/consents | Separate pickup notices from promotional opt-ins. | List and record detail. Show customer id, purpose, channel, allowed, changed at, recorded by. | Filter, Inspect, withdraw | crm.consents: API-CRM-017–022 |


#### 14.2.14 M14 Pickup and delivery


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-DLV-01 | Pickup and delivery > Channel orders | /dlv/channel-orders | Deduplicate external orders using outlet, channel and partner reference. | List and record detail. Show order id, partner code, external ref, promised at. | Filter, Inspect, accept, reject | dlv.channel_orders: API-DLV-001–007 |
| UI-DLV-02 | Pickup and delivery > Pickup queue | /dlv/pickup-queue | Show a pickup reference without exposing guest details. | List and record detail. Show order id, public code, ready at, collected at. | Filter, Inspect, announce, collect | dlv.pickup_queue: API-DLV-008–014 |
| UI-DLV-03 | Pickup and delivery > Dispatches | /dlv/dispatches | Record courier handoff separately from delivery completion. | List and record detail. Show order id, courier ref, delivery address, promised at, proof ref. | Filter, Inspect, release, complete | dlv.dispatches: API-DLV-015–021 |
| UI-DLV-04 | Pickup and delivery > Partner settlements | /dlv/partner-settlements | Record platform fees separately from gross food sales. | List and record detail. Show channel order id, gross, fee, net, currency, received. | Filter, Inspect, reconcile | dlv.partner_settlements: API-DLV-022–027 |


#### 14.2.15 M15 Shift close and accounting


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-FIN-01 | Shift close and accounting > Shifts | /fin/shifts | Restrict a register and currency to one open drawer session. | List and record detail. Show terminal id, cashier id, opened at, currency, float amount, business date. | Filter, Inspect, start, close | fin.shifts: API-FIN-001–005 |
| UI-FIN-02 | Shift close and accounting > Cash entries | /fin/cash-entries | Post signed movements for cash sales, refunds, payouts and drops. | List and record detail. Show shift id, tender id, signed amount, reason code, event ref. | Filter, Inspect, record, reverse | fin.cash_entries: API-FIN-006–009 |
| UI-FIN-03 | Shift close and accounting > Closings | /fin/closings | Calculate drawer difference using cash movements and opening float. | List and record detail. Show shift id, expected, counted, difference, reviewed by. | Filter, Inspect, review | fin.closings: API-FIN-010–015 |
| UI-FIN-04 | Shift close and accounting > Journals | /fin/journals | Balance each accounting export event within one currency. | List and record detail. Show event ref, account code, debit, credit, currency, posting date. | Filter, Inspect, export | fin.journals: API-FIN-016–018 |
| UI-FIN-05 | Shift close and accounting > Close register | /fin/workspace | Close register across linked records. | Outlet, employee, source document, amount or quantity, current state and authorized actions. | Review source, confirm action and reconcile result | fin.shifts: API-FIN-001–005; fin.cash_entries: API-FIN-006–009; fin.closings: API-FIN-010–015 |


#### 14.2.16 M16 Reporting and audit


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-RPT-01 | Reporting and audit > Report runs | /rpt/report-runs | Apply the assigned outlet and cost-visibility policy to reports. | List and record detail. Show requested by, report code, filters, cutoff at. | Filter, Inspect, run | rpt.report_runs: API-RPT-001–004 |
| UI-RPT-02 | Reporting and audit > Audit events | /rpt/audit-events | Log changes to prices, recipes, comps, voids, refunds and approvals. | List and record detail. Show actor ref, action code, source ref, occurred at, before after. | Filter, Inspect, review | rpt.audit_events: API-RPT-005–007 |
| UI-RPT-03 | Reporting and audit > Imports | /rpt/imports | Stage menu, recipe and opening inventory data before live activation. | List and record detail. Show source digest, batch type, row count, errors. | Filter, Inspect, validate, commit | rpt.imports: API-RPT-008–014 |
| UI-RPT-04 | Reporting and audit > Device jobs | /rpt/device-jobs | Queue station and receipt output durably alongside the source transaction. | List and record detail. Show terminal id, station id, source ref, job type, operation key, outcome. | Filter, Inspect, dispatch, retry | rpt.device_jobs: API-RPT-015–019 |


#### 14.2.17 Authentication


| Screen ID | Sidebar Screen | URL Route | Page Purpose | Layout, Table Columns and Forms | Search, Filters and Actions | API Mapping |
|---|---|---|---|---|---|---|
| UI-AUT-01 | Login | /login | Authenticate staff and select an authorized branch. | Login, verification challenge, branch and register. | Sign in, verify, sign out | iam.auth: API-IAM-027–030 |


### 14.3 Screen Inventory and Application Sitemap


The application has 70 screens. Routes are prefixed by the locale (`/en`, `/km`). Detail routes follow `/<list route>/[id]` and creation routes `/<list route>/new`.

| Screen ID | Module | Sidebar path | Route |
|---|---|---|---|
| UI-IAM-01 | M01 Outlet administration | Outlet administration > Outlets | /iam/outlets |
| UI-IAM-02 | M01 Outlet administration | Outlet administration > Terminals | /iam/terminals |
| UI-IAM-03 | M01 Outlet administration | Outlet administration > Users | /iam/users |
| UI-IAM-04 | M01 Outlet administration | Outlet administration > Grants | /iam/grants |
| UI-MNU-01 | M02 Menu and modifiers | Menu and modifiers > Menu items | /mnu/menu-items |
| UI-MNU-02 | M02 Menu and modifiers | Menu and modifiers > Variants | /mnu/variants |
| UI-MNU-03 | M02 Menu and modifiers | Menu and modifiers > Modifier groups | /mnu/modifier-groups |
| UI-MNU-04 | M02 Menu and modifiers | Menu and modifiers > Options | /mnu/options |
| UI-PRC-01 | M03 Prices, deals and charges | Prices, deals and charges > Price books | /prc/price-books |
| UI-PRC-02 | M03 Prices, deals and charges | Prices, deals and charges > Offers | /prc/offers |
| UI-PRC-03 | M03 Prices, deals and charges | Prices, deals and charges > Charges | /prc/charges |
| UI-PRC-04 | M03 Prices, deals and charges | Prices, deals and charges > Overrides | /prc/overrides |
| UI-FLR-01 | M04 Tables and guest service | Tables and guest service > Areas | /flr/areas |
| UI-FLR-02 | M04 Tables and guest service | Tables and guest service > Dining tables | /flr/dining-tables |
| UI-FLR-03 | M04 Tables and guest service | Tables and guest service > Table sessions | /flr/table-sessions |
| UI-FLR-04 | M04 Tables and guest service | Tables and guest service > Seat allocations | /flr/seat-allocations |
| UI-ORD-01 | M05 Order entry and fulfillment | Order entry and fulfillment > Orders | /ord/orders |
| UI-ORD-02 | M05 Order entry and fulfillment | Order entry and fulfillment > Order lines | /ord/order-lines |
| UI-ORD-03 | M05 Order entry and fulfillment | Order entry and fulfillment > Line options | /ord/line-options |
| UI-ORD-04 | M05 Order entry and fulfillment | Order entry and fulfillment > Handoffs | /ord/handoffs |
| UI-KDS-01 | M06 Kitchen and barista display | Kitchen and barista display > Stations | /kds/stations |
| UI-KDS-02 | M06 Kitchen and barista display | Kitchen and barista display > Tickets | /kds/tickets |
| UI-KDS-03 | M06 Kitchen and barista display | Kitchen and barista display > Ticket items | /kds/ticket-items |
| UI-KDS-04 | M06 Kitchen and barista display | Kitchen and barista display > Remakes | /kds/remakes |
| UI-BIL-01 | M07 Checks, splitting and receipts | Checks, splitting and receipts > Checks | /bil/checks |
| UI-BIL-02 | M07 Checks, splitting and receipts | Checks, splitting and receipts > Check lines | /bil/check-lines |
| UI-BIL-03 | M07 Checks, splitting and receipts | Checks, splitting and receipts > Splits | /bil/splits |
| UI-BIL-04 | M07 Checks, splitting and receipts | Checks, splitting and receipts > Receipts | /bil/receipts |
| UI-PAY-01 | M08 Payments and refunds | Payments and refunds > Tenders | /pay/tenders |
| UI-PAY-02 | M08 Payments and refunds | Payments and refunds > Payment events | /pay/payment-events |
| UI-PAY-03 | M08 Payments and refunds | Payments and refunds > Refunds | /pay/refunds |
| UI-PAY-04 | M08 Payments and refunds | Payments and refunds > Fx rates | /pay/fx-rates |
| UI-REC-01 | M09 Recipes and batch preparation | Recipes and batch preparation > Recipes | /rec/recipes |
| UI-REC-02 | M09 Recipes and batch preparation | Recipes and batch preparation > Components | /rec/components |
| UI-REC-03 | M09 Recipes and batch preparation | Recipes and batch preparation > Prep batches | /rec/prep-batches |
| UI-REC-04 | M09 Recipes and batch preparation | Recipes and batch preparation > Usage events | /rec/usage-events |
| UI-INV-01 | M10 Ingredients and outlet stock | Ingredients and outlet stock > Ingredients | /inv/ingredients |
| UI-INV-02 | M10 Ingredients and outlet stock | Ingredients and outlet stock > Lots | /inv/lots |
| UI-INV-03 | M10 Ingredients and outlet stock | Ingredients and outlet stock > Movements | /inv/movements |
| UI-INV-04 | M10 Ingredients and outlet stock | Ingredients and outlet stock > Locations | /inv/locations |
| UI-PUR-01 | M11 Purchasing and branch transfers | Purchasing and branch transfers > Suppliers | /pur/suppliers |
| UI-PUR-02 | M11 Purchasing and branch transfers | Purchasing and branch transfers > Purchase orders | /pur/purchase-orders |
| UI-PUR-03 | M11 Purchasing and branch transfers | Purchasing and branch transfers > Goods receipts | /pur/goods-receipts |
| UI-PUR-04 | M11 Purchasing and branch transfers | Purchasing and branch transfers > Transfers | /pur/transfers |
| UI-CNT-01 | M12 Waste and stock counts | Waste and stock counts > Waste | /cnt/waste |
| UI-CNT-02 | M12 Waste and stock counts | Waste and stock counts > Counts | /cnt/counts |
| UI-CNT-03 | M12 Waste and stock counts | Waste and stock counts > Count lines | /cnt/count-lines |
| UI-CNT-04 | M12 Waste and stock counts | Waste and stock counts > Adjustments | /cnt/adjustments |
| UI-CRM-01 | M13 Customers and loyalty | Customers and loyalty > Customers | /crm/customers |
| UI-CRM-02 | M13 Customers and loyalty | Customers and loyalty > Loyalty rules | /crm/loyalty-rules |
| UI-CRM-03 | M13 Customers and loyalty | Customers and loyalty > Point events | /crm/point-events |
| UI-CRM-04 | M13 Customers and loyalty | Customers and loyalty > Consents | /crm/consents |
| UI-DLV-01 | M14 Pickup and delivery | Pickup and delivery > Channel orders | /dlv/channel-orders |
| UI-DLV-02 | M14 Pickup and delivery | Pickup and delivery > Pickup queue | /dlv/pickup-queue |
| UI-DLV-03 | M14 Pickup and delivery | Pickup and delivery > Dispatches | /dlv/dispatches |
| UI-DLV-04 | M14 Pickup and delivery | Pickup and delivery > Partner settlements | /dlv/partner-settlements |
| UI-FIN-01 | M15 Shift close and accounting | Shift close and accounting > Shifts | /fin/shifts |
| UI-FIN-02 | M15 Shift close and accounting | Shift close and accounting > Cash entries | /fin/cash-entries |
| UI-FIN-03 | M15 Shift close and accounting | Shift close and accounting > Closings | /fin/closings |
| UI-FIN-04 | M15 Shift close and accounting | Shift close and accounting > Journals | /fin/journals |
| UI-RPT-01 | M16 Reporting and audit | Reporting and audit > Report runs | /rpt/report-runs |
| UI-RPT-02 | M16 Reporting and audit | Reporting and audit > Audit events | /rpt/audit-events |
| UI-RPT-03 | M16 Reporting and audit | Reporting and audit > Imports | /rpt/imports |
| UI-RPT-04 | M16 Reporting and audit | Reporting and audit > Device jobs | /rpt/device-jobs |
| UI-AUT-01 | M01 Outlet administration | Login | /login |
| UI-ORD-05 | M05 Order entry and fulfillment | Order entry and fulfillment > Quick sale | /ord/workspace |
| UI-KDS-05 | M06 Kitchen and barista display | Kitchen and barista display > Expediter view | /kds/workspace |
| UI-BIL-05 | M07 Checks, splitting and receipts | Checks, splitting and receipts > Split and settle | /bil/workspace |
| UI-FIN-05 | M15 Shift close and accounting | Shift close and accounting > Close register | /fin/workspace |
| UI-INV-05 | M10 Ingredients and outlet stock | Ingredients and outlet stock > Replenishment | /inv/workspace |


### 14.4 UI and API Mapping


Every functional requirement that has a user interface is mapped to its screens; requirements without a screen are backend-only behaviours (listed in Appendix N). Each screen action invokes the endpoints listed for that screen in Section 14.2, and each endpoint carries the permission code shown in Section 15.

| Screen ID | Functional requirements implemented | Endpoints (count) |
|---|---|---|
| UI-IAM-01 | FR-001, FR-002 | 6 |
| UI-IAM-02 | FR-003, FR-004 | 7 |
| UI-IAM-03 | FR-005, FR-006 | 6 |
| UI-IAM-04 | FR-007, FR-008 | 7 |
| UI-MNU-01 | FR-009, FR-010, FR-017, FR-018 | 7 |
| UI-MNU-02 | FR-011, FR-012, FR-017 | 6 |
| UI-MNU-03 | FR-013, FR-014 | 6 |
| UI-MNU-04 | FR-015, FR-016 | 6 |
| UI-PRC-01 | FR-019, FR-020 | 6 |
| UI-PRC-02 | FR-021, FR-022 | 7 |
| UI-PRC-03 | FR-023, FR-024 | 6 |
| UI-PRC-04 | FR-025, FR-026, FR-063 | 7 |
| UI-FLR-01 | FR-027, FR-028 | 6 |
| UI-FLR-02 | FR-029, FR-030 | 7 |
| UI-FLR-03 | FR-031, FR-032 | 7 |
| UI-FLR-04 | FR-033, FR-034 | 6 |
| UI-ORD-01 | FR-018, FR-035, FR-036, FR-043 | 6 |
| UI-ORD-02 | FR-037, FR-038, FR-044 | 6 |
| UI-ORD-03 | FR-039, FR-040 | 6 |
| UI-ORD-04 | FR-041, FR-042 | 6 |
| UI-KDS-01 | FR-045, FR-046 | 6 |
| UI-KDS-02 | FR-044, FR-047, FR-048, FR-053, FR-054 | 8 |
| UI-KDS-03 | FR-049, FR-050 | 6 |
| UI-KDS-04 | FR-051, FR-052 | 6 |
| UI-BIL-01 | FR-055, FR-056, FR-063, FR-064 | 7 |
| UI-BIL-02 | FR-057, FR-058 | 6 |
| UI-BIL-03 | FR-059, FR-060, FR-064 | 7 |
| UI-BIL-04 | FR-061, FR-062 | 7 |
| UI-PAY-01 | FR-043, FR-065, FR-066 | 7 |
| UI-PAY-02 | FR-067, FR-068 | 4 |
| UI-PAY-03 | FR-069, FR-070 | 8 |
| UI-PAY-04 | FR-071, FR-072 | 6 |
| UI-REC-01 | FR-073, FR-074 | 7 |
| UI-REC-02 | FR-075, FR-076 | 6 |
| UI-REC-03 | FR-077, FR-078 | 7 |
| UI-REC-04 | FR-079, FR-080 | 4 |
| UI-INV-01 | FR-081, FR-082 | 6 |
| UI-INV-02 | FR-083, FR-084 | 7 |
| UI-INV-03 | FR-085, FR-086 | 3 |
| UI-INV-04 | FR-087, FR-088 | 6 |
| UI-PUR-01 | FR-089, FR-090 | 7 |
| UI-PUR-02 | FR-091, FR-092 | 8 |
| UI-PUR-03 | FR-093, FR-094 | 7 |
| UI-PUR-04 | FR-095, FR-096 | 8 |
| UI-CNT-01 | FR-097, FR-098 | 5 |
| UI-CNT-02 | FR-099, FR-100 | 7 |
| UI-CNT-03 | FR-101, FR-102 | 5 |
| UI-CNT-04 | FR-103, FR-104 | 7 |
| UI-CRM-01 | FR-105, FR-106 | 5 |
| UI-CRM-02 | FR-107, FR-108 | 6 |
| UI-CRM-03 | FR-109, FR-110 | 5 |
| UI-CRM-04 | FR-111, FR-112 | 6 |
| UI-DLV-01 | FR-113, FR-114 | 7 |
| UI-DLV-02 | FR-115, FR-116 | 7 |
| UI-DLV-03 | FR-117, FR-118 | 7 |
| UI-DLV-04 | FR-119, FR-120 | 6 |
| UI-FIN-01 | FR-121, FR-122 | 5 |
| UI-FIN-02 | FR-123, FR-124 | 4 |
| UI-FIN-03 | FR-125, FR-126 | 6 |
| UI-FIN-04 | FR-127, FR-128 | 3 |
| UI-RPT-01 | FR-129, FR-130 | 4 |
| UI-RPT-02 | FR-131, FR-132 | 3 |
| UI-RPT-03 | FR-133, FR-134 | 7 |
| UI-RPT-04 | FR-054, FR-135, FR-136 | 5 |
| UI-AUT-01 | — | 4 |
| UI-ORD-05 | FR-015, FR-016, FR-018, FR-035, FR-036, FR-037, FR-038, FR-043, FR-044, FR-055, FR-056, FR-063, FR-064 | 25 |
| UI-KDS-05 | FR-041, FR-042, FR-044, FR-047, FR-048, FR-049, FR-050, FR-053, FR-054 | 20 |
| UI-BIL-05 | FR-043, FR-057, FR-058, FR-059, FR-060, FR-061, FR-062, FR-064, FR-065, FR-066 | 27 |
| UI-FIN-05 | FR-121, FR-122, FR-123, FR-124, FR-125, FR-126 | 15 |
| UI-INV-05 | FR-081, FR-082, FR-083, FR-084, FR-091, FR-092 | 21 |


## 15. API Specifications


### 15.1 Contract conventions

All URLs begin /api/v1 and return scoped JSON. Use row_version on mutable commands. Require an Idempotency-Key for order firing, preparation start, tender posting, refund submission, stock posting and receipt generation. Bind keys to merchant, operation and normalized payload. Return the stored result on identical retry and 409 on changed content. List queries accept bounded pagination and a stable ID tie-breaker. Every failure returns a correlation ID and a safe recovery instruction.

### 15.1.1 Real-time station contract

Each station event carries event ID, outlet, station, ticket reference, source revision, item quantity and preparation text. Each device acknowledges the last durable sequence it displayed. A gap triggers a full station refresh. A later amendment supersedes an unstarted revision, while started items require a reasoned disposition. Discard stale transitions without decrementing inventory again.

### 15.2 M01 Outlet administration Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-IAM-001 | GET | /api/v1/outlets | List outlets (paged, filtered, sorted, scoped). | iam.outlets:V | Query: page, page_size, sort, filter, q → 200 Page[OutletListItem]; 401/403/422. |
| API-IAM-002 | POST | /api/v1/outlets | Create outlets (draft for documents). | iam.outlets:C | OutletCreate → 201 OutletRead; 409 DUPLICATE_*, 422. |
| API-IAM-003 | GET | /api/v1/outlets/{id} | Get one outlets with lines and links. | iam.outlets:V | → 200 OutletRead; 404. |
| API-IAM-004 | PATCH | /api/v1/outlets/{id} | Update outlets (draft/editable fields only). | iam.outlets:U | OutletUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-IAM-005 | POST | /api/v1/outlets/{id}/activate | Activate action on outlets. | iam.outlets:M | ActivateRequest (source ID, version where applicable, parameters) → 200 OutletRead; 409 INVALID_STATE, 422. |
| API-IAM-006 | GET | /api/v1/outlets/{id}/history | Read-only view "history" of outlets. | iam.outlets:V | Query parameters → 200 HistoryResponse. |
| API-IAM-007 | GET | /api/v1/terminals | List terminals (paged, filtered, sorted, scoped). | iam.terminals:V | Query: page, page_size, sort, filter, q → 200 Page[TerminalListItem]; 401/403/422. |
| API-IAM-008 | POST | /api/v1/terminals | Create terminals (draft for documents). | iam.terminals:C | TerminalCreate → 201 TerminalRead; 409 DUPLICATE_*, 422. |
| API-IAM-009 | GET | /api/v1/terminals/{id} | Get one terminals with lines and links. | iam.terminals:V | → 200 TerminalRead; 404. |
| API-IAM-010 | PATCH | /api/v1/terminals/{id} | Update terminals (draft/editable fields only). | iam.terminals:U | TerminalUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-IAM-011 | POST | /api/v1/terminals/{id}/pair | Pair action on terminals. | iam.terminals:M | PairRequest (source ID, version where applicable, parameters) → 200 TerminalRead; 409 INVALID_STATE, 422. |
| API-IAM-012 | POST | /api/v1/terminals/{id}/revoke | Revoke action on terminals. | iam.terminals:M | RevokeRequest (source ID, version where applicable, reason) → 200 TerminalRead; 409 INVALID_STATE, 422. |
| API-IAM-013 | GET | /api/v1/terminals/{id}/history | Read-only view "history" of terminals. | iam.terminals:V | Query parameters → 200 HistoryResponse. |
| API-IAM-014 | GET | /api/v1/users | List users (paged, filtered, sorted, scoped). | iam.users:V | Query: page, page_size, sort, filter, q → 200 Page[UserListItem]; 401/403/422. |
| API-IAM-015 | POST | /api/v1/users | Create users (draft for documents). | iam.users:C | UserCreate → 201 UserRead; 409 DUPLICATE_*, 422. |
| API-IAM-016 | GET | /api/v1/users/{id} | Get one users with lines and links. | iam.users:V | → 200 UserRead; 404. |
| API-IAM-017 | PATCH | /api/v1/users/{id} | Update users (draft/editable fields only). | iam.users:U | UserUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-IAM-018 | POST | /api/v1/users/{id}/disable | Disable action on users. | iam.users:M | DisableRequest (source ID, version where applicable, reason) → 200 UserRead; 409 INVALID_STATE, 422. |
| API-IAM-019 | GET | /api/v1/users/{id}/history | Read-only view "history" of users. | iam.users:V | Query parameters → 200 HistoryResponse. |
| API-IAM-020 | GET | /api/v1/grants | List grants (paged, filtered, sorted, scoped). | iam.grants:V | Query: page, page_size, sort, filter, q → 200 Page[GrantListItem]; 401/403/422. |
| API-IAM-021 | POST | /api/v1/grants | Create grants (draft for documents). | iam.grants:C | GrantCreate → 201 GrantRead; 409 DUPLICATE_*, 422. |
| API-IAM-022 | GET | /api/v1/grants/{id} | Get one grants with lines and links. | iam.grants:V | → 200 GrantRead; 404. |
| API-IAM-023 | PATCH | /api/v1/grants/{id} | Update grants (draft/editable fields only). | iam.grants:U | GrantUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-IAM-024 | POST | /api/v1/grants/{id}/assign | Assign action on grants. | iam.grants:M | AssignRequest (source ID, version where applicable, parameters) → 200 GrantRead; 409 INVALID_STATE, 422. |
| API-IAM-025 | POST | /api/v1/grants/{id}/revoke | Revoke action on grants. | iam.grants:M | RevokeRequest (source ID, version where applicable, reason) → 200 GrantRead; 409 INVALID_STATE, 422. |
| API-IAM-026 | GET | /api/v1/grants/{id}/history | Read-only view "history" of grants. | iam.grants:V | Query parameters → 200 HistoryResponse. |
| API-IAM-027 | POST | /api/v1/auth/login | Login action on staff session. | Public (credential challenge) | LoginRequest (source ID, version where applicable, parameters) → 200 AuthRead; 409 INVALID_STATE, 422. |
| API-IAM-028 | POST | /api/v1/auth/challenge | Challenge action on staff session. | Public (credential challenge) | ChallengeRequest (source ID, version where applicable, parameters) → 200 AuthRead; 409 INVALID_STATE, 422. |
| API-IAM-029 | POST | /api/v1/auth/refresh | Refresh action on staff session. | Public (credential challenge) | RefreshRequest (source ID, version where applicable, parameters) → 200 AuthRead; 409 INVALID_STATE, 422. |
| API-IAM-030 | POST | /api/v1/auth/logout | Logout action on staff session. | Authenticated user (own data) | LogoutRequest (source ID, version where applicable, parameters) → 200 AuthRead; 409 INVALID_STATE, 422. |


### 15.3 M02 Menu and modifiers Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-MNU-001 | GET | /api/v1/menu-items | List menu items (paged, filtered, sorted, scoped). | mnu.menu_items:V | Query: page, page_size, sort, filter, q → 200 Page[MenuItemListItem]; 401/403/422. |
| API-MNU-002 | POST | /api/v1/menu-items | Create menu items (draft for documents). | mnu.menu_items:C | MenuItemCreate → 201 MenuItemRead; 409 DUPLICATE_*, 422. |
| API-MNU-003 | GET | /api/v1/menu-items/{id} | Get one menu items with lines and links. | mnu.menu_items:V | → 200 MenuItemRead; 404. |
| API-MNU-004 | PATCH | /api/v1/menu-items/{id} | Update menu items (draft/editable fields only). | mnu.menu_items:U | MenuItemUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-MNU-005 | POST | /api/v1/menu-items/{id}/publish | Publish action on menu items. | mnu.menu_items:M | PublishRequest (source ID, version where applicable, parameters) → 200 MenuItemRead; 409 INVALID_STATE, 422. |
| API-MNU-006 | POST | /api/v1/menu-items/{id}/retire | Retire action on menu items. | mnu.menu_items:M | RetireRequest (source ID, version where applicable, parameters) → 200 MenuItemRead; 409 INVALID_STATE, 422. |
| API-MNU-007 | GET | /api/v1/menu-items/{id}/history | Read-only view "history" of menu items. | mnu.menu_items:V | Query parameters → 200 HistoryResponse. |
| API-MNU-008 | GET | /api/v1/variants | List variants (paged, filtered, sorted, scoped). | mnu.variants:V | Query: page, page_size, sort, filter, q → 200 Page[VariantListItem]; 401/403/422. |
| API-MNU-009 | POST | /api/v1/variants | Create variants (draft for documents). | mnu.variants:C | VariantCreate → 201 VariantRead; 409 DUPLICATE_*, 422. |
| API-MNU-010 | GET | /api/v1/variants/{id} | Get one variants with lines and links. | mnu.variants:V | → 200 VariantRead; 404. |
| API-MNU-011 | PATCH | /api/v1/variants/{id} | Update variants (draft/editable fields only). | mnu.variants:U | VariantUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-MNU-012 | POST | /api/v1/variants/{id}/activate | Activate action on variants. | mnu.variants:M | ActivateRequest (source ID, version where applicable, parameters) → 200 VariantRead; 409 INVALID_STATE, 422. |
| API-MNU-013 | GET | /api/v1/variants/{id}/history | Read-only view "history" of variants. | mnu.variants:V | Query parameters → 200 HistoryResponse. |
| API-MNU-014 | GET | /api/v1/modifier-groups | List modifier groups (paged, filtered, sorted, scoped). | mnu.modifier_groups:V | Query: page, page_size, sort, filter, q → 200 Page[ModifierGroupListItem]; 401/403/422. |
| API-MNU-015 | POST | /api/v1/modifier-groups | Create modifier groups (draft for documents). | mnu.modifier_groups:C | ModifierGroupCreate → 201 ModifierGroupRead; 409 DUPLICATE_*, 422. |
| API-MNU-016 | GET | /api/v1/modifier-groups/{id} | Get one modifier groups with lines and links. | mnu.modifier_groups:V | → 200 ModifierGroupRead; 404. |
| API-MNU-017 | PATCH | /api/v1/modifier-groups/{id} | Update modifier groups (draft/editable fields only). | mnu.modifier_groups:U | ModifierGroupUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-MNU-018 | POST | /api/v1/modifier-groups/{id}/publish | Publish action on modifier groups. | mnu.modifier_groups:M | PublishRequest (source ID, version where applicable, parameters) → 200 ModifierGroupRead; 409 INVALID_STATE, 422. |
| API-MNU-019 | GET | /api/v1/modifier-groups/{id}/history | Read-only view "history" of modifier groups. | mnu.modifier_groups:V | Query parameters → 200 HistoryResponse. |
| API-MNU-020 | GET | /api/v1/options | List options (paged, filtered, sorted, scoped). | mnu.options:V | Query: page, page_size, sort, filter, q → 200 Page[OptionListItem]; 401/403/422. |
| API-MNU-021 | POST | /api/v1/options | Create options (draft for documents). | mnu.options:C | OptionCreate → 201 OptionRead; 409 DUPLICATE_*, 422. |
| API-MNU-022 | GET | /api/v1/options/{id} | Get one options with lines and links. | mnu.options:V | → 200 OptionRead; 404. |
| API-MNU-023 | PATCH | /api/v1/options/{id} | Update options (draft/editable fields only). | mnu.options:U | OptionUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-MNU-024 | POST | /api/v1/options/{id}/activate | Activate action on options. | mnu.options:M | ActivateRequest (source ID, version where applicable, parameters) → 200 OptionRead; 409 INVALID_STATE, 422. |
| API-MNU-025 | GET | /api/v1/options/{id}/history | Read-only view "history" of options. | mnu.options:V | Query parameters → 200 HistoryResponse. |


### 15.4 M03 Prices, deals and charges Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-PRC-001 | GET | /api/v1/price-books | List price books (paged, filtered, sorted, scoped). | prc.price_books:V | Query: page, page_size, sort, filter, q → 200 Page[PriceBookListItem]; 401/403/422. |
| API-PRC-002 | POST | /api/v1/price-books | Create price books (draft for documents). | prc.price_books:C | PriceBookCreate → 201 PriceBookRead; 409 DUPLICATE_*, 422. |
| API-PRC-003 | GET | /api/v1/price-books/{id} | Get one price books with lines and links. | prc.price_books:V | → 200 PriceBookRead; 404. |
| API-PRC-004 | PATCH | /api/v1/price-books/{id} | Update price books (draft/editable fields only). | prc.price_books:U | PriceBookUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PRC-005 | POST | /api/v1/price-books/{id}/publish | Publish action on price books. | prc.price_books:M | PublishRequest (source ID, version where applicable, parameters) → 200 PriceBookRead; 409 INVALID_STATE, 422. |
| API-PRC-006 | GET | /api/v1/price-books/{id}/history | Read-only view "history" of price books. | prc.price_books:V | Query parameters → 200 HistoryResponse. |
| API-PRC-007 | GET | /api/v1/offers | List offers (paged, filtered, sorted, scoped). | prc.offers:V | Query: page, page_size, sort, filter, q → 200 Page[OfferListItem]; 401/403/422. |
| API-PRC-008 | POST | /api/v1/offers | Create offers (draft for documents). | prc.offers:C | OfferCreate → 201 OfferRead; 409 DUPLICATE_*, 422. |
| API-PRC-009 | GET | /api/v1/offers/{id} | Get one offers with lines and links. | prc.offers:V | → 200 OfferRead; 404. |
| API-PRC-010 | PATCH | /api/v1/offers/{id} | Update offers (draft/editable fields only). | prc.offers:U | OfferUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PRC-011 | POST | /api/v1/offers/{id}/activate | Activate action on offers. | prc.offers:M | ActivateRequest (source ID, version where applicable, parameters) → 200 OfferRead; 409 INVALID_STATE, 422. |
| API-PRC-012 | POST | /api/v1/offers/{id}/pause | Pause action on offers. | prc.offers:M | PauseRequest (source ID, version where applicable, parameters) → 200 OfferRead; 409 INVALID_STATE, 422. |
| API-PRC-013 | GET | /api/v1/offers/{id}/history | Read-only view "history" of offers. | prc.offers:V | Query parameters → 200 HistoryResponse. |
| API-PRC-014 | GET | /api/v1/charges | List charges (paged, filtered, sorted, scoped). | prc.charges:V | Query: page, page_size, sort, filter, q → 200 Page[ChargeListItem]; 401/403/422. |
| API-PRC-015 | POST | /api/v1/charges | Create charges (draft for documents). | prc.charges:C | ChargeCreate → 201 ChargeRead; 409 DUPLICATE_*, 422. |
| API-PRC-016 | GET | /api/v1/charges/{id} | Get one charges with lines and links. | prc.charges:V | → 200 ChargeRead; 404. |
| API-PRC-017 | PATCH | /api/v1/charges/{id} | Update charges (draft/editable fields only). | prc.charges:U | ChargeUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PRC-018 | POST | /api/v1/charges/{id}/publish | Publish action on charges. | prc.charges:M | PublishRequest (source ID, version where applicable, parameters) → 200 ChargeRead; 409 INVALID_STATE, 422. |
| API-PRC-019 | GET | /api/v1/charges/{id}/history | Read-only view "history" of charges. | prc.charges:V | Query parameters → 200 HistoryResponse. |
| API-PRC-020 | GET | /api/v1/overrides | List overrides (paged, filtered, sorted, scoped). | prc.overrides:V | Query: page, page_size, sort, filter, q → 200 Page[OverrideListItem]; 401/403/422. |
| API-PRC-021 | POST | /api/v1/overrides | Create overrides (draft for documents). | prc.overrides:C | OverrideCreate → 201 OverrideRead; 409 DUPLICATE_*, 422. |
| API-PRC-022 | GET | /api/v1/overrides/{id} | Get one overrides with lines and links. | prc.overrides:V | → 200 OverrideRead; 404. |
| API-PRC-023 | PATCH | /api/v1/overrides/{id} | Update overrides (draft/editable fields only). | prc.overrides:U | OverrideUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PRC-024 | POST | /api/v1/overrides/{id}/approve | Check approval limit and separation of duties before recording the decision. | prc.overrides:M | ApproveRequest (source ID, version where applicable, parameters) → 200 OverrideRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PRC-025 | POST | /api/v1/overrides/{id}/reject | Reject action on overrides. | prc.overrides:M | RejectRequest (source ID, version where applicable, reason) → 200 OverrideRead; 409 INVALID_STATE, 422. |
| API-PRC-026 | GET | /api/v1/overrides/{id}/history | Read-only view "history" of overrides. | prc.overrides:V | Query parameters → 200 HistoryResponse. |


### 15.5 M04 Tables and guest service Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-FLR-001 | GET | /api/v1/areas | List areas (paged, filtered, sorted, scoped). | flr.areas:V | Query: page, page_size, sort, filter, q → 200 Page[AreaListItem]; 401/403/422. |
| API-FLR-002 | POST | /api/v1/areas | Create areas (draft for documents). | flr.areas:C | AreaCreate → 201 AreaRead; 409 DUPLICATE_*, 422. |
| API-FLR-003 | GET | /api/v1/areas/{id} | Get one areas with lines and links. | flr.areas:V | → 200 AreaRead; 404. |
| API-FLR-004 | PATCH | /api/v1/areas/{id} | Update areas (draft/editable fields only). | flr.areas:U | AreaUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-FLR-005 | POST | /api/v1/areas/{id}/activate | Activate action on areas. | flr.areas:M | ActivateRequest (source ID, version where applicable, parameters) → 200 AreaRead; 409 INVALID_STATE, 422. |
| API-FLR-006 | GET | /api/v1/areas/{id}/history | Read-only view "history" of areas. | flr.areas:V | Query parameters → 200 HistoryResponse. |
| API-FLR-007 | GET | /api/v1/dining-tables | List dining tables (paged, filtered, sorted, scoped). | flr.dining_tables:V | Query: page, page_size, sort, filter, q → 200 Page[DiningTableListItem]; 401/403/422. |
| API-FLR-008 | POST | /api/v1/dining-tables | Create dining tables (draft for documents). | flr.dining_tables:C | DiningTableCreate → 201 DiningTableRead; 409 DUPLICATE_*, 422. |
| API-FLR-009 | GET | /api/v1/dining-tables/{id} | Get one dining tables with lines and links. | flr.dining_tables:V | → 200 DiningTableRead; 404. |
| API-FLR-010 | PATCH | /api/v1/dining-tables/{id} | Update dining tables (draft/editable fields only). | flr.dining_tables:U | DiningTableUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-FLR-011 | POST | /api/v1/dining-tables/{id}/seat | Seat action on dining tables. | flr.dining_tables:M | SeatRequest (source ID, version where applicable, parameters) → 200 DiningTableRead; 409 INVALID_STATE, 422. |
| API-FLR-012 | POST | /api/v1/dining-tables/{id}/release | Release action on dining tables. | flr.dining_tables:M | ReleaseRequest (source ID, version where applicable, parameters) → 200 DiningTableRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-FLR-013 | GET | /api/v1/dining-tables/{id}/history | Read-only view "history" of dining tables. | flr.dining_tables:V | Query parameters → 200 HistoryResponse. |
| API-FLR-014 | GET | /api/v1/table-sessions | List table sessions (paged, filtered, sorted, scoped). | flr.table_sessions:V | Query: page, page_size, sort, filter, q → 200 Page[TableSessionListItem]; 401/403/422. |
| API-FLR-015 | POST | /api/v1/table-sessions | Create table sessions (draft for documents). | flr.table_sessions:C | TableSessionCreate → 201 TableSessionRead; 409 DUPLICATE_*, 422. |
| API-FLR-016 | GET | /api/v1/table-sessions/{id} | Get one table sessions with lines and links. | flr.table_sessions:V | → 200 TableSessionRead; 404. |
| API-FLR-017 | PATCH | /api/v1/table-sessions/{id} | Update table sessions (draft/editable fields only). | flr.table_sessions:U | TableSessionUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-FLR-018 | POST | /api/v1/table-sessions/{id}/move | Move action on table sessions. | flr.table_sessions:M | MoveRequest (source ID, version where applicable, parameters) → 200 TableSessionRead; 409 INVALID_STATE, 422. |
| API-FLR-019 | POST | /api/v1/table-sessions/{id}/merge | Merge action on table sessions. | flr.table_sessions:M | MergeRequest (source ID, version where applicable, parameters) → 200 TableSessionRead; 409 INVALID_STATE, 422. |
| API-FLR-020 | GET | /api/v1/table-sessions/{id}/history | Read-only view "history" of table sessions. | flr.table_sessions:V | Query parameters → 200 HistoryResponse. |
| API-FLR-021 | GET | /api/v1/seat-allocations | List seat allocations (paged, filtered, sorted, scoped). | flr.seat_allocations:V | Query: page, page_size, sort, filter, q → 200 Page[SeatAllocationListItem]; 401/403/422. |
| API-FLR-022 | POST | /api/v1/seat-allocations | Create seat allocations (draft for documents). | flr.seat_allocations:C | SeatAllocationCreate → 201 SeatAllocationRead; 409 DUPLICATE_*, 422. |
| API-FLR-023 | GET | /api/v1/seat-allocations/{id} | Get one seat allocations with lines and links. | flr.seat_allocations:V | → 200 SeatAllocationRead; 404. |
| API-FLR-024 | PATCH | /api/v1/seat-allocations/{id} | Update seat allocations (draft/editable fields only). | flr.seat_allocations:U | SeatAllocationUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-FLR-025 | POST | /api/v1/seat-allocations/{id}/assign | Assign action on seat allocations. | flr.seat_allocations:M | AssignRequest (source ID, version where applicable, parameters) → 200 SeatAllocationRead; 409 INVALID_STATE, 422. |
| API-FLR-026 | GET | /api/v1/seat-allocations/{id}/history | Read-only view "history" of seat allocations. | flr.seat_allocations:V | Query parameters → 200 HistoryResponse. |


### 15.6 M05 Order entry and fulfillment Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-ORD-001 | GET | /api/v1/orders | List orders (paged, filtered, sorted, scoped). | ord.orders:V | Query: page, page_size, sort, filter, q → 200 Page[OrderListItem]; 401/403/422. |
| API-ORD-002 | GET | /api/v1/orders/{id} | Get one orders with lines and links. | ord.orders:V | → 200 OrderRead; 404. |
| API-ORD-003 | POST | /api/v1/orders/{id}/submit | Submit action on orders. | ord.orders:M | SubmitRequest (source ID, version where applicable, parameters) → 200 OrderRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-ORD-004 | POST | /api/v1/orders/{id}/cancel | Cancel action on orders. | ord.orders:M | CancelRequest (source ID, version where applicable, reason) → 200 OrderRead; 409 INVALID_STATE, 422. |
| API-ORD-005 | POST | /api/v1/orders/open | Open action on orders. | ord.orders:M | OpenRequest (source ID, version where applicable, parameters) → 200 OrderRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-ORD-006 | GET | /api/v1/orders/{id}/history | Read-only view "history" of orders. | ord.orders:V | Query parameters → 200 HistoryResponse. |
| API-ORD-007 | GET | /api/v1/order-lines | List order lines (paged, filtered, sorted, scoped). | ord.order_lines:V | Query: page, page_size, sort, filter, q → 200 Page[OrderLineListItem]; 401/403/422. |
| API-ORD-008 | GET | /api/v1/order-lines/{id} | Get one order lines with lines and links. | ord.order_lines:V | → 200 OrderLineRead; 404. |
| API-ORD-009 | POST | /api/v1/order-lines/{id}/amend | Amend action on order lines. | ord.order_lines:M | AmendRequest (source ID, version where applicable, parameters) → 200 OrderLineRead; 409 INVALID_STATE, 422. |
| API-ORD-010 | POST | /api/v1/order-lines/{id}/void | Void action on order lines. | ord.order_lines:M | VoidRequest (source ID, version where applicable, reason) → 200 OrderLineRead; 409 INVALID_STATE, 422. |
| API-ORD-011 | POST | /api/v1/order-lines/add | Add action on order lines. | ord.order_lines:M | AddRequest (source ID, version where applicable, parameters) → 200 OrderLineRead; 409 INVALID_STATE, 422. |
| API-ORD-012 | GET | /api/v1/order-lines/{id}/history | Read-only view "history" of order lines. | ord.order_lines:V | Query parameters → 200 HistoryResponse. |
| API-ORD-013 | GET | /api/v1/line-options | List line options (paged, filtered, sorted, scoped). | ord.line_options:V | Query: page, page_size, sort, filter, q → 200 Page[LineOptionListItem]; 401/403/422. |
| API-ORD-014 | POST | /api/v1/line-options | Create line options (draft for documents). | ord.line_options:C | LineOptionCreate → 201 LineOptionRead; 409 DUPLICATE_*, 422. |
| API-ORD-015 | GET | /api/v1/line-options/{id} | Get one line options with lines and links. | ord.line_options:V | → 200 LineOptionRead; 404. |
| API-ORD-016 | PATCH | /api/v1/line-options/{id} | Update line options (draft/editable fields only). | ord.line_options:U | LineOptionUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-ORD-017 | POST | /api/v1/line-options/{id}/apply | Apply action on line options. | ord.line_options:M | ApplyRequest (source ID, version where applicable, parameters) → 200 LineOptionRead; 409 INVALID_STATE, 422. |
| API-ORD-018 | GET | /api/v1/line-options/{id}/history | Read-only view "history" of line options. | ord.line_options:V | Query parameters → 200 HistoryResponse. |
| API-ORD-019 | GET | /api/v1/handoffs | List handoffs (paged, filtered, sorted, scoped). | ord.handoffs:V | Query: page, page_size, sort, filter, q → 200 Page[HandoffListItem]; 401/403/422. |
| API-ORD-020 | POST | /api/v1/handoffs | Create handoffs (draft for documents). | ord.handoffs:C | HandoffCreate → 201 HandoffRead; 409 DUPLICATE_*, 422. |
| API-ORD-021 | GET | /api/v1/handoffs/{id} | Get one handoffs with lines and links. | ord.handoffs:V | → 200 HandoffRead; 404. |
| API-ORD-022 | PATCH | /api/v1/handoffs/{id} | Update handoffs (draft/editable fields only). | ord.handoffs:U | HandoffUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-ORD-023 | POST | /api/v1/handoffs/{id}/complete | Complete action on handoffs. | ord.handoffs:M | CompleteRequest (source ID, version where applicable, parameters) → 200 HandoffRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-ORD-024 | GET | /api/v1/handoffs/{id}/history | Read-only view "history" of handoffs. | ord.handoffs:V | Query parameters → 200 HistoryResponse. |


### 15.7 M06 Kitchen and barista display Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-KDS-001 | GET | /api/v1/stations | List stations (paged, filtered, sorted, scoped). | kds.stations:V | Query: page, page_size, sort, filter, q → 200 Page[StationListItem]; 401/403/422. |
| API-KDS-002 | POST | /api/v1/stations | Create stations (draft for documents). | kds.stations:C | StationCreate → 201 StationRead; 409 DUPLICATE_*, 422. |
| API-KDS-003 | GET | /api/v1/stations/{id} | Get one stations with lines and links. | kds.stations:V | → 200 StationRead; 404. |
| API-KDS-004 | PATCH | /api/v1/stations/{id} | Update stations (draft/editable fields only). | kds.stations:U | StationUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-KDS-005 | POST | /api/v1/stations/{id}/activate | Activate action on stations. | kds.stations:M | ActivateRequest (source ID, version where applicable, parameters) → 200 StationRead; 409 INVALID_STATE, 422. |
| API-KDS-006 | GET | /api/v1/stations/{id}/history | Read-only view "history" of stations. | kds.stations:V | Query parameters → 200 HistoryResponse. |
| API-KDS-007 | GET | /api/v1/tickets | List tickets (paged, filtered, sorted, scoped). | kds.tickets:V | Query: page, page_size, sort, filter, q → 200 Page[TicketListItem]; 401/403/422. |
| API-KDS-008 | POST | /api/v1/tickets | Create tickets (draft for documents). | kds.tickets:C | TicketCreate → 201 TicketRead; 409 DUPLICATE_*, 422. |
| API-KDS-009 | GET | /api/v1/tickets/{id} | Get one tickets with lines and links. | kds.tickets:V | → 200 TicketRead; 404. |
| API-KDS-010 | PATCH | /api/v1/tickets/{id} | Update tickets (draft/editable fields only). | kds.tickets:U | TicketUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-KDS-011 | POST | /api/v1/tickets/{id}/acknowledge | Acknowledge action on tickets. | kds.tickets:M | AcknowledgeRequest (source ID, version where applicable, parameters) → 200 TicketRead; 409 INVALID_STATE, 422. |
| API-KDS-012 | POST | /api/v1/tickets/{id}/ready | Ready action on tickets. | kds.tickets:M | ReadyRequest (source ID, version where applicable, parameters) → 200 TicketRead; 409 INVALID_STATE, 422. |
| API-KDS-013 | POST | /api/v1/tickets/start | Start action on tickets. | kds.tickets:M | StartRequest (source ID, version where applicable, parameters) → 200 TicketRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-KDS-014 | GET | /api/v1/tickets/{id}/history | Read-only view "history" of tickets. | kds.tickets:V | Query parameters → 200 HistoryResponse. |
| API-KDS-015 | GET | /api/v1/ticket-items | List ticket items (paged, filtered, sorted, scoped). | kds.ticket_items:V | Query: page, page_size, sort, filter, q → 200 Page[TicketItemListItem]; 401/403/422. |
| API-KDS-016 | GET | /api/v1/ticket-items/{id} | Get one ticket items with lines and links. | kds.ticket_items:V | → 200 TicketItemRead; 404. |
| API-KDS-017 | POST | /api/v1/ticket-items/{id}/finish | Finish action on ticket items. | kds.ticket_items:M | FinishRequest (source ID, version where applicable, parameters) → 200 TicketItemRead; 409 INVALID_STATE, 422. |
| API-KDS-018 | POST | /api/v1/ticket-items/{id}/cancel | Cancel action on ticket items. | kds.ticket_items:M | CancelRequest (source ID, version where applicable, reason) → 200 TicketItemRead; 409 INVALID_STATE, 422. |
| API-KDS-019 | POST | /api/v1/ticket-items/start | Start action on ticket items. | kds.ticket_items:M | StartRequest (source ID, version where applicable, parameters) → 200 TicketItemRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-KDS-020 | GET | /api/v1/ticket-items/{id}/history | Read-only view "history" of ticket items. | kds.ticket_items:V | Query parameters → 200 HistoryResponse. |
| API-KDS-021 | GET | /api/v1/remakes | List remakes (paged, filtered, sorted, scoped). | kds.remakes:V | Query: page, page_size, sort, filter, q → 200 Page[RemakeListItem]; 401/403/422. |
| API-KDS-022 | POST | /api/v1/remakes | Create remakes (draft for documents). | kds.remakes:C | RemakeCreate → 201 RemakeRead; 409 DUPLICATE_*, 422. |
| API-KDS-023 | GET | /api/v1/remakes/{id} | Get one remakes with lines and links. | kds.remakes:V | → 200 RemakeRead; 404. |
| API-KDS-024 | PATCH | /api/v1/remakes/{id} | Update remakes (draft/editable fields only). | kds.remakes:U | RemakeUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-KDS-025 | POST | /api/v1/remakes/{id}/authorize | Authorize action on remakes. | kds.remakes:M | AuthorizeRequest (source ID, version where applicable, parameters) → 200 RemakeRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-KDS-026 | GET | /api/v1/remakes/{id}/history | Read-only view "history" of remakes. | kds.remakes:V | Query parameters → 200 HistoryResponse. |


### 15.8 M07 Checks, splitting and receipts Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-BIL-001 | GET | /api/v1/checks | List checks (paged, filtered, sorted, scoped). | bil.checks:V | Query: page, page_size, sort, filter, q → 200 Page[CheckListItem]; 401/403/422. |
| API-BIL-002 | POST | /api/v1/checks | Create checks (draft for documents). | bil.checks:C | CheckCreate → 201 CheckRead; 409 DUPLICATE_*, 422. |
| API-BIL-003 | GET | /api/v1/checks/{id} | Get one checks with lines and links. | bil.checks:V | → 200 CheckRead; 404. |
| API-BIL-004 | PATCH | /api/v1/checks/{id} | Update checks (draft/editable fields only). | bil.checks:U | CheckUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-BIL-005 | POST | /api/v1/checks/{id}/calculate | Compute all applicable amounts from versioned inputs on the server. | bil.checks:M | CalculateRequest (source ID, version where applicable, parameters) → 200 CheckRead; 409 INVALID_STATE, 422. |
| API-BIL-006 | POST | /api/v1/checks/{id}/close | Close action on checks. | bil.checks:M | CloseRequest (source ID, version where applicable, parameters) → 200 CheckRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-BIL-007 | GET | /api/v1/checks/{id}/history | Read-only view "history" of checks. | bil.checks:V | Query parameters → 200 HistoryResponse. |
| API-BIL-008 | GET | /api/v1/check-lines | List check lines (paged, filtered, sorted, scoped). | bil.check_lines:V | Query: page, page_size, sort, filter, q → 200 Page[CheckLineListItem]; 401/403/422. |
| API-BIL-009 | POST | /api/v1/check-lines | Create check lines (draft for documents). | bil.check_lines:C | CheckLineCreate → 201 CheckLineRead; 409 DUPLICATE_*, 422. |
| API-BIL-010 | GET | /api/v1/check-lines/{id} | Get one check lines with lines and links. | bil.check_lines:V | → 200 CheckLineRead; 404. |
| API-BIL-011 | PATCH | /api/v1/check-lines/{id} | Update check lines (draft/editable fields only). | bil.check_lines:U | CheckLineUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-BIL-012 | POST | /api/v1/check-lines/{id}/allocate | Allocate action on check lines. | bil.check_lines:M | AllocateRequest (source ID, version where applicable, parameters) → 200 CheckLineRead; 409 INVALID_STATE, 422. |
| API-BIL-013 | GET | /api/v1/check-lines/{id}/history | Read-only view "history" of check lines. | bil.check_lines:V | Query parameters → 200 HistoryResponse. |
| API-BIL-014 | GET | /api/v1/splits | List splits (paged, filtered, sorted, scoped). | bil.splits:V | Query: page, page_size, sort, filter, q → 200 Page[SplitListItem]; 401/403/422. |
| API-BIL-015 | POST | /api/v1/splits | Create splits (draft for documents). | bil.splits:C | SplitCreate → 201 SplitRead; 409 DUPLICATE_*, 422. |
| API-BIL-016 | GET | /api/v1/splits/{id} | Get one splits with lines and links. | bil.splits:V | → 200 SplitRead; 404. |
| API-BIL-017 | PATCH | /api/v1/splits/{id} | Update splits (draft/editable fields only). | bil.splits:U | SplitUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-BIL-018 | POST | /api/v1/splits/{id}/commit | Commit action on splits. | bil.splits:M | CommitRequest (source ID, version where applicable, parameters) → 200 SplitRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-BIL-019 | POST | /api/v1/splits/{id}/reverse | Append a compensating event with the original reference and reason. | bil.splits:M | ReverseRequest (source ID, version where applicable, reason) → 200 SplitRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-BIL-020 | GET | /api/v1/splits/{id}/history | Read-only view "history" of splits. | bil.splits:V | Query parameters → 200 HistoryResponse. |
| API-BIL-021 | GET | /api/v1/receipts | List receipts (paged, filtered, sorted, scoped). | bil.receipts:V | Query: page, page_size, sort, filter, q → 200 Page[ReceiptListItem]; 401/403/422. |
| API-BIL-022 | POST | /api/v1/receipts | Create receipts (draft for documents). | bil.receipts:C | ReceiptCreate → 201 ReceiptRead; 409 DUPLICATE_*, 422. |
| API-BIL-023 | GET | /api/v1/receipts/{id} | Get one receipts with lines and links. | bil.receipts:V | → 200 ReceiptRead; 404. |
| API-BIL-024 | PATCH | /api/v1/receipts/{id} | Update receipts (draft/editable fields only). | bil.receipts:U | ReceiptUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-BIL-025 | POST | /api/v1/receipts/{id}/issue | Issue action on receipts. | bil.receipts:M | IssueRequest (source ID, version where applicable, parameters) → 200 ReceiptRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-BIL-026 | POST | /api/v1/receipts/{id}/reprint | Reprint action on receipts. | bil.receipts:M | ReprintRequest (source ID, version where applicable, parameters) → 200 ReceiptRead; 409 INVALID_STATE, 422. |
| API-BIL-027 | GET | /api/v1/receipts/{id}/history | Read-only view "history" of receipts. | bil.receipts:V | Query parameters → 200 HistoryResponse. |


### 15.9 M08 Payments and refunds Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-PAY-001 | GET | /api/v1/tenders | List tenders (paged, filtered, sorted, scoped). | pay.tenders:V | Query: page, page_size, sort, filter, q → 200 Page[TenderListItem]; 401/403/422. |
| API-PAY-002 | POST | /api/v1/tenders | Create tenders (draft for documents). | pay.tenders:C | TenderCreate → 201 TenderRead; 409 DUPLICATE_*, 422. |
| API-PAY-003 | GET | /api/v1/tenders/{id} | Get one tenders with lines and links. | pay.tenders:V | → 200 TenderRead; 404. |
| API-PAY-004 | PATCH | /api/v1/tenders/{id} | Update tenders (draft/editable fields only). | pay.tenders:U | TenderUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PAY-005 | POST | /api/v1/tenders/{id}/authorize | Authorize action on tenders. | pay.tenders:M | AuthorizeRequest (source ID, version where applicable, parameters) → 200 TenderRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PAY-006 | POST | /api/v1/tenders/{id}/post | Validate source version, commit once and return the durable posting reference. | pay.tenders:M | PostRequest (source ID, version where applicable, parameters) → 200 TenderRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-PAY-007 | GET | /api/v1/tenders/{id}/history | Read-only view "history" of tenders. | pay.tenders:V | Query parameters → 200 HistoryResponse. |
| API-PAY-008 | GET | /api/v1/payment-events | List payment events (paged, filtered, sorted, scoped). | pay.payment_events:V | Query: page, page_size, sort, filter, q → 200 Page[PaymentEventListItem]; 401/403/422. |
| API-PAY-009 | GET | /api/v1/payment-events/{id} | Get one payment events with lines and links. | pay.payment_events:V | → 200 PaymentEventRead; 404. |
| API-PAY-010 | POST | /api/v1/payment-events/{id}/reconcile | Reconcile action on payment events. | pay.payment_events:M | ReconcileRequest (source ID, version where applicable, parameters) → 200 PaymentEventRead; 409 INVALID_STATE, 422. |
| API-PAY-011 | POST | /api/v1/payment-events/ingest | Authenticate and deduplicate the provider event before assigning a settlement. | pay.payment_events:M | IngestRequest (source ID, version where applicable, parameters) → 200 PaymentEventRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PAY-012 | GET | /api/v1/refunds | List refunds (paged, filtered, sorted, scoped). | pay.refunds:V | Query: page, page_size, sort, filter, q → 200 Page[RefundListItem]; 401/403/422. |
| API-PAY-013 | POST | /api/v1/refunds | Create refunds (draft for documents). | pay.refunds:C | RefundCreate → 201 RefundRead; 409 DUPLICATE_*, 422. |
| API-PAY-014 | GET | /api/v1/refunds/{id} | Get one refunds with lines and links. | pay.refunds:V | → 200 RefundRead; 404. |
| API-PAY-015 | PATCH | /api/v1/refunds/{id} | Update refunds (draft/editable fields only). | pay.refunds:U | RefundUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PAY-016 | POST | /api/v1/refunds/{id}/approve | Check approval limit and separation of duties before recording the decision. | pay.refunds:M | ApproveRequest (source ID, version where applicable, parameters) → 200 RefundRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PAY-017 | POST | /api/v1/refunds/{id}/submit | Submit action on refunds. | pay.refunds:M | SubmitRequest (source ID, version where applicable, parameters) → 200 RefundRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-PAY-018 | POST | /api/v1/refunds/{id}/reconcile | Reconcile action on refunds. | pay.refunds:M | ReconcileRequest (source ID, version where applicable, parameters) → 200 RefundRead; 409 INVALID_STATE, 422. |
| API-PAY-019 | GET | /api/v1/refunds/{id}/history | Read-only view "history" of refunds. | pay.refunds:V | Query parameters → 200 HistoryResponse. |
| API-PAY-020 | GET | /api/v1/fx-rates | List fx rates (paged, filtered, sorted, scoped). | pay.fx_rates:V | Query: page, page_size, sort, filter, q → 200 Page[FxRateListItem]; 401/403/422. |
| API-PAY-021 | POST | /api/v1/fx-rates | Create fx rates (draft for documents). | pay.fx_rates:C | FxRateCreate → 201 FxRateRead; 409 DUPLICATE_*, 422. |
| API-PAY-022 | GET | /api/v1/fx-rates/{id} | Get one fx rates with lines and links. | pay.fx_rates:V | → 200 FxRateRead; 404. |
| API-PAY-023 | PATCH | /api/v1/fx-rates/{id} | Update fx rates (draft/editable fields only). | pay.fx_rates:U | FxRateUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PAY-024 | POST | /api/v1/fx-rates/{id}/publish | Publish action on fx rates. | pay.fx_rates:M | PublishRequest (source ID, version where applicable, parameters) → 200 FxRateRead; 409 INVALID_STATE, 422. |
| API-PAY-025 | GET | /api/v1/fx-rates/{id}/history | Read-only view "history" of fx rates. | pay.fx_rates:V | Query parameters → 200 HistoryResponse. |


### 15.10 M09 Recipes and batch preparation Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-REC-001 | GET | /api/v1/recipes | List recipes (paged, filtered, sorted, scoped). | rec.recipes:V | Query: page, page_size, sort, filter, q → 200 Page[RecipeListItem]; 401/403/422. |
| API-REC-002 | POST | /api/v1/recipes | Create recipes (draft for documents). | rec.recipes:C | RecipeCreate → 201 RecipeRead; 409 DUPLICATE_*, 422. |
| API-REC-003 | GET | /api/v1/recipes/{id} | Get one recipes with lines and links. | rec.recipes:V | → 200 RecipeRead; 404. |
| API-REC-004 | PATCH | /api/v1/recipes/{id} | Update recipes (draft/editable fields only). | rec.recipes:U | RecipeUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-REC-005 | POST | /api/v1/recipes/{id}/publish | Publish action on recipes. | rec.recipes:M | PublishRequest (source ID, version where applicable, parameters) → 200 RecipeRead; 409 INVALID_STATE, 422. |
| API-REC-006 | POST | /api/v1/recipes/{id}/retire | Retire action on recipes. | rec.recipes:M | RetireRequest (source ID, version where applicable, parameters) → 200 RecipeRead; 409 INVALID_STATE, 422. |
| API-REC-007 | GET | /api/v1/recipes/{id}/history | Read-only view "history" of recipes. | rec.recipes:V | Query parameters → 200 HistoryResponse. |
| API-REC-008 | GET | /api/v1/components | List components (paged, filtered, sorted, scoped). | rec.components:V | Query: page, page_size, sort, filter, q → 200 Page[ComponentListItem]; 401/403/422. |
| API-REC-009 | POST | /api/v1/components | Create components (draft for documents). | rec.components:C | ComponentCreate → 201 ComponentRead; 409 DUPLICATE_*, 422. |
| API-REC-010 | GET | /api/v1/components/{id} | Get one components with lines and links. | rec.components:V | → 200 ComponentRead; 404. |
| API-REC-011 | PATCH | /api/v1/components/{id} | Update components (draft/editable fields only). | rec.components:U | ComponentUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-REC-012 | POST | /api/v1/components/{id}/validate | Validate action on components. | rec.components:M | ValidateRequest (source ID, version where applicable, parameters) → 200 ComponentRead; 409 INVALID_STATE, 422. |
| API-REC-013 | GET | /api/v1/components/{id}/history | Read-only view "history" of components. | rec.components:V | Query parameters → 200 HistoryResponse. |
| API-REC-014 | GET | /api/v1/prep-batches | List prep batches (paged, filtered, sorted, scoped). | rec.prep_batches:V | Query: page, page_size, sort, filter, q → 200 Page[PrepBatcheListItem]; 401/403/422. |
| API-REC-015 | POST | /api/v1/prep-batches | Create prep batches (draft for documents). | rec.prep_batches:C | PrepBatcheCreate → 201 PrepBatcheRead; 409 DUPLICATE_*, 422. |
| API-REC-016 | GET | /api/v1/prep-batches/{id} | Get one prep batches with lines and links. | rec.prep_batches:V | → 200 PrepBatcheRead; 404. |
| API-REC-017 | PATCH | /api/v1/prep-batches/{id} | Update prep batches (draft/editable fields only). | rec.prep_batches:U | PrepBatcheUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-REC-018 | POST | /api/v1/prep-batches/{id}/post | Validate source version, commit once and return the durable posting reference. | rec.prep_batches:M | PostRequest (source ID, version where applicable, parameters) → 200 PrepBatcheRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-REC-019 | POST | /api/v1/prep-batches/{id}/reverse | Append a compensating event with the original reference and reason. | rec.prep_batches:M | ReverseRequest (source ID, version where applicable, reason) → 200 PrepBatcheRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-REC-020 | GET | /api/v1/prep-batches/{id}/history | Read-only view "history" of prep batches. | rec.prep_batches:V | Query parameters → 200 HistoryResponse. |
| API-REC-021 | GET | /api/v1/usage-events | List usage events (paged, filtered, sorted, scoped). | rec.usage_events:V | Query: page, page_size, sort, filter, q → 200 Page[UsageEventListItem]; 401/403/422. |
| API-REC-022 | GET | /api/v1/usage-events/{id} | Get one usage events with lines and links. | rec.usage_events:V | → 200 UsageEventRead; 404. |
| API-REC-023 | POST | /api/v1/usage-events/{id}/post | Validate source version, commit once and return the durable posting reference. | rec.usage_events:M | PostRequest (source ID, version where applicable, parameters) → 200 UsageEventRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-REC-024 | POST | /api/v1/usage-events/{id}/reverse | Append a compensating event with the original reference and reason. | rec.usage_events:M | ReverseRequest (source ID, version where applicable, reason) → 200 UsageEventRead; 409 INVALID_STATE, 422. Idempotency-Key. |


### 15.11 M10 Ingredients and outlet stock Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-INV-001 | GET | /api/v1/ingredients | List ingredients (paged, filtered, sorted, scoped). | inv.ingredients:V | Query: page, page_size, sort, filter, q → 200 Page[IngredientListItem]; 401/403/422. |
| API-INV-002 | POST | /api/v1/ingredients | Create ingredients (draft for documents). | inv.ingredients:C | IngredientCreate → 201 IngredientRead; 409 DUPLICATE_*, 422. |
| API-INV-003 | GET | /api/v1/ingredients/{id} | Get one ingredients with lines and links. | inv.ingredients:V | → 200 IngredientRead; 404. |
| API-INV-004 | PATCH | /api/v1/ingredients/{id} | Update ingredients (draft/editable fields only). | inv.ingredients:U | IngredientUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-INV-005 | POST | /api/v1/ingredients/{id}/activate | Activate action on ingredients. | inv.ingredients:M | ActivateRequest (source ID, version where applicable, parameters) → 200 IngredientRead; 409 INVALID_STATE, 422. |
| API-INV-006 | GET | /api/v1/ingredients/{id}/history | Read-only view "history" of ingredients. | inv.ingredients:V | Query parameters → 200 HistoryResponse. |
| API-INV-007 | GET | /api/v1/lots | List lots (paged, filtered, sorted, scoped). | inv.lots:V | Query: page, page_size, sort, filter, q → 200 Page[LotListItem]; 401/403/422. |
| API-INV-008 | POST | /api/v1/lots | Create lots (draft for documents). | inv.lots:C | LotCreate → 201 LotRead; 409 DUPLICATE_*, 422. |
| API-INV-009 | GET | /api/v1/lots/{id} | Get one lots with lines and links. | inv.lots:V | → 200 LotRead; 404. |
| API-INV-010 | PATCH | /api/v1/lots/{id} | Update lots (draft/editable fields only). | inv.lots:U | LotUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-INV-011 | POST | /api/v1/lots/{id}/receive | Receive action on lots. | inv.lots:M | ReceiveRequest (source ID, version where applicable, parameters) → 200 LotRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-INV-012 | POST | /api/v1/lots/{id}/quarantine | Quarantine action on lots. | inv.lots:M | QuarantineRequest (source ID, version where applicable, parameters) → 200 LotRead; 409 INVALID_STATE, 422. |
| API-INV-013 | GET | /api/v1/lots/{id}/history | Read-only view "history" of lots. | inv.lots:V | Query parameters → 200 HistoryResponse. |
| API-INV-014 | GET | /api/v1/movements | List movements (paged, filtered, sorted, scoped). | inv.movements:V | Query: page, page_size, sort, filter, q → 200 Page[MovementListItem]; 401/403/422. |
| API-INV-015 | GET | /api/v1/movements/{id} | Get one movements with lines and links. | inv.movements:V | → 200 MovementRead; 404. |
| API-INV-016 | POST | /api/v1/movements/{id}/reverse | Append a compensating event with the original reference and reason. | inv.movements:M | ReverseRequest (source ID, version where applicable, reason) → 200 MovementRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-INV-017 | GET | /api/v1/locations | List locations (paged, filtered, sorted, scoped). | inv.locations:V | Query: page, page_size, sort, filter, q → 200 Page[LocationListItem]; 401/403/422. |
| API-INV-018 | POST | /api/v1/locations | Create locations (draft for documents). | inv.locations:C | LocationCreate → 201 LocationRead; 409 DUPLICATE_*, 422. |
| API-INV-019 | GET | /api/v1/locations/{id} | Get one locations with lines and links. | inv.locations:V | → 200 LocationRead; 404. |
| API-INV-020 | PATCH | /api/v1/locations/{id} | Update locations (draft/editable fields only). | inv.locations:U | LocationUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-INV-021 | POST | /api/v1/locations/{id}/activate | Activate action on locations. | inv.locations:M | ActivateRequest (source ID, version where applicable, parameters) → 200 LocationRead; 409 INVALID_STATE, 422. |
| API-INV-022 | GET | /api/v1/locations/{id}/history | Read-only view "history" of locations. | inv.locations:V | Query parameters → 200 HistoryResponse. |


### 15.12 M11 Purchasing and branch transfers Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-PUR-001 | GET | /api/v1/suppliers | List suppliers (paged, filtered, sorted, scoped). | pur.suppliers:V | Query: page, page_size, sort, filter, q → 200 Page[SupplierListItem]; 401/403/422. |
| API-PUR-002 | POST | /api/v1/suppliers | Create suppliers (draft for documents). | pur.suppliers:C | SupplierCreate → 201 SupplierRead; 409 DUPLICATE_*, 422. |
| API-PUR-003 | GET | /api/v1/suppliers/{id} | Get one suppliers with lines and links. | pur.suppliers:V | → 200 SupplierRead; 404. |
| API-PUR-004 | PATCH | /api/v1/suppliers/{id} | Update suppliers (draft/editable fields only). | pur.suppliers:U | SupplierUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PUR-005 | POST | /api/v1/suppliers/{id}/approve | Check approval limit and separation of duties before recording the decision. | pur.suppliers:M | ApproveRequest (source ID, version where applicable, parameters) → 200 SupplierRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PUR-006 | POST | /api/v1/suppliers/{id}/suspend | Suspend action on suppliers. | pur.suppliers:M | SuspendRequest (source ID, version where applicable, parameters) → 200 SupplierRead; 409 INVALID_STATE, 422. |
| API-PUR-007 | GET | /api/v1/suppliers/{id}/history | Read-only view "history" of suppliers. | pur.suppliers:V | Query parameters → 200 HistoryResponse. |
| API-PUR-008 | GET | /api/v1/purchase-orders | List purchase orders (paged, filtered, sorted, scoped). | pur.purchase_orders:V | Query: page, page_size, sort, filter, q → 200 Page[PurchaseOrderListItem]; 401/403/422. |
| API-PUR-009 | POST | /api/v1/purchase-orders | Create purchase orders (draft for documents). | pur.purchase_orders:C | PurchaseOrderCreate → 201 PurchaseOrderRead; 409 DUPLICATE_*, 422. |
| API-PUR-010 | GET | /api/v1/purchase-orders/{id} | Get one purchase orders with lines and links. | pur.purchase_orders:V | → 200 PurchaseOrderRead; 404. |
| API-PUR-011 | PATCH | /api/v1/purchase-orders/{id} | Update purchase orders (draft/editable fields only). | pur.purchase_orders:U | PurchaseOrderUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PUR-012 | POST | /api/v1/purchase-orders/{id}/submit | Submit action on purchase orders. | pur.purchase_orders:M | SubmitRequest (source ID, version where applicable, parameters) → 200 PurchaseOrderRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-PUR-013 | POST | /api/v1/purchase-orders/{id}/approve | Check approval limit and separation of duties before recording the decision. | pur.purchase_orders:M | ApproveRequest (source ID, version where applicable, parameters) → 200 PurchaseOrderRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PUR-014 | POST | /api/v1/purchase-orders/{id}/close | Close action on purchase orders. | pur.purchase_orders:M | CloseRequest (source ID, version where applicable, parameters) → 200 PurchaseOrderRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PUR-015 | GET | /api/v1/purchase-orders/{id}/history | Read-only view "history" of purchase orders. | pur.purchase_orders:V | Query parameters → 200 HistoryResponse. |
| API-PUR-016 | GET | /api/v1/goods-receipts | List goods receipts (paged, filtered, sorted, scoped). | pur.goods_receipts:V | Query: page, page_size, sort, filter, q → 200 Page[GoodsReceiptListItem]; 401/403/422. |
| API-PUR-017 | POST | /api/v1/goods-receipts | Create goods receipts (draft for documents). | pur.goods_receipts:C | GoodsReceiptCreate → 201 GoodsReceiptRead; 409 DUPLICATE_*, 422. |
| API-PUR-018 | GET | /api/v1/goods-receipts/{id} | Get one goods receipts with lines and links. | pur.goods_receipts:V | → 200 GoodsReceiptRead; 404. |
| API-PUR-019 | PATCH | /api/v1/goods-receipts/{id} | Update goods receipts (draft/editable fields only). | pur.goods_receipts:U | GoodsReceiptUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PUR-020 | POST | /api/v1/goods-receipts/{id}/post | Validate source version, commit once and return the durable posting reference. | pur.goods_receipts:M | PostRequest (source ID, version where applicable, parameters) → 200 GoodsReceiptRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-PUR-021 | POST | /api/v1/goods-receipts/{id}/reverse | Append a compensating event with the original reference and reason. | pur.goods_receipts:M | ReverseRequest (source ID, version where applicable, reason) → 200 GoodsReceiptRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PUR-022 | GET | /api/v1/goods-receipts/{id}/history | Read-only view "history" of goods receipts. | pur.goods_receipts:V | Query parameters → 200 HistoryResponse. |
| API-PUR-023 | GET | /api/v1/transfers | List transfers (paged, filtered, sorted, scoped). | pur.transfers:V | Query: page, page_size, sort, filter, q → 200 Page[TransferListItem]; 401/403/422. |
| API-PUR-024 | POST | /api/v1/transfers | Create transfers (draft for documents). | pur.transfers:C | TransferCreate → 201 TransferRead; 409 DUPLICATE_*, 422. |
| API-PUR-025 | GET | /api/v1/transfers/{id} | Get one transfers with lines and links. | pur.transfers:V | → 200 TransferRead; 404. |
| API-PUR-026 | PATCH | /api/v1/transfers/{id} | Update transfers (draft/editable fields only). | pur.transfers:U | TransferUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-PUR-027 | POST | /api/v1/transfers/{id}/dispatch | Dispatch action on transfers. | pur.transfers:M | DispatchRequest (source ID, version where applicable, parameters) → 200 TransferRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-PUR-028 | POST | /api/v1/transfers/{id}/receive | Receive action on transfers. | pur.transfers:M | ReceiveRequest (source ID, version where applicable, parameters) → 200 TransferRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-PUR-029 | POST | /api/v1/transfers/{id}/dispute | Dispute action on transfers. | pur.transfers:M | DisputeRequest (source ID, version where applicable, reason) → 200 TransferRead; 409 INVALID_STATE, 422. |
| API-PUR-030 | GET | /api/v1/transfers/{id}/history | Read-only view "history" of transfers. | pur.transfers:V | Query parameters → 200 HistoryResponse. |


### 15.13 M12 Waste and stock counts Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-CNT-001 | GET | /api/v1/waste | List waste (paged, filtered, sorted, scoped). | cnt.waste:V | Query: page, page_size, sort, filter, q → 200 Page[WasteListItem]; 401/403/422. |
| API-CNT-002 | GET | /api/v1/waste/{id} | Get one waste with lines and links. | cnt.waste:V | → 200 WasteRead; 404. |
| API-CNT-003 | POST | /api/v1/waste/{id}/approve | Check approval limit and separation of duties before recording the decision. | cnt.waste:M | ApproveRequest (source ID, version where applicable, parameters) → 200 WasteRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CNT-004 | POST | /api/v1/waste/record | Record action on waste. | cnt.waste:M | RecordRequest (source ID, version where applicable, parameters) → 200 WasteRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CNT-005 | GET | /api/v1/waste/{id}/history | Read-only view "history" of waste. | cnt.waste:V | Query parameters → 200 HistoryResponse. |
| API-CNT-006 | GET | /api/v1/counts | List counts (paged, filtered, sorted, scoped). | cnt.counts:V | Query: page, page_size, sort, filter, q → 200 Page[CountListItem]; 401/403/422. |
| API-CNT-007 | POST | /api/v1/counts | Create counts (draft for documents). | cnt.counts:C | CountCreate → 201 CountRead; 409 DUPLICATE_*, 422. |
| API-CNT-008 | GET | /api/v1/counts/{id} | Get one counts with lines and links. | cnt.counts:V | → 200 CountRead; 404. |
| API-CNT-009 | PATCH | /api/v1/counts/{id} | Update counts (draft/editable fields only). | cnt.counts:U | CountUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-CNT-010 | POST | /api/v1/counts/{id}/freeze | Freeze action on counts. | cnt.counts:M | FreezeRequest (source ID, version where applicable, parameters) → 200 CountRead; 409 INVALID_STATE, 422. |
| API-CNT-011 | POST | /api/v1/counts/{id}/close | Close action on counts. | cnt.counts:M | CloseRequest (source ID, version where applicable, parameters) → 200 CountRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CNT-012 | GET | /api/v1/counts/{id}/history | Read-only view "history" of counts. | cnt.counts:V | Query parameters → 200 HistoryResponse. |
| API-CNT-013 | GET | /api/v1/count-lines | List count lines (paged, filtered, sorted, scoped). | cnt.count_lines:V | Query: page, page_size, sort, filter, q → 200 Page[CountLineListItem]; 401/403/422. |
| API-CNT-014 | GET | /api/v1/count-lines/{id} | Get one count lines with lines and links. | cnt.count_lines:V | → 200 CountLineRead; 404. |
| API-CNT-015 | POST | /api/v1/count-lines/{id}/recount | Recount action on count lines. | cnt.count_lines:M | RecountRequest (source ID, version where applicable, parameters) → 200 CountLineRead; 409 INVALID_STATE, 422. |
| API-CNT-016 | POST | /api/v1/count-lines/record | Record action on count lines. | cnt.count_lines:M | RecordRequest (source ID, version where applicable, parameters) → 200 CountLineRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CNT-017 | GET | /api/v1/count-lines/{id}/history | Read-only view "history" of count lines. | cnt.count_lines:V | Query parameters → 200 HistoryResponse. |
| API-CNT-018 | GET | /api/v1/adjustments | List adjustments (paged, filtered, sorted, scoped). | cnt.adjustments:V | Query: page, page_size, sort, filter, q → 200 Page[AdjustmentListItem]; 401/403/422. |
| API-CNT-019 | POST | /api/v1/adjustments | Create adjustments (draft for documents). | cnt.adjustments:C | AdjustmentCreate → 201 AdjustmentRead; 409 DUPLICATE_*, 422. |
| API-CNT-020 | GET | /api/v1/adjustments/{id} | Get one adjustments with lines and links. | cnt.adjustments:V | → 200 AdjustmentRead; 404. |
| API-CNT-021 | PATCH | /api/v1/adjustments/{id} | Update adjustments (draft/editable fields only). | cnt.adjustments:U | AdjustmentUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-CNT-022 | POST | /api/v1/adjustments/{id}/approve | Check approval limit and separation of duties before recording the decision. | cnt.adjustments:M | ApproveRequest (source ID, version where applicable, parameters) → 200 AdjustmentRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CNT-023 | POST | /api/v1/adjustments/{id}/post | Validate source version, commit once and return the durable posting reference. | cnt.adjustments:M | PostRequest (source ID, version where applicable, parameters) → 200 AdjustmentRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-CNT-024 | GET | /api/v1/adjustments/{id}/history | Read-only view "history" of adjustments. | cnt.adjustments:V | Query parameters → 200 HistoryResponse. |


### 15.14 M13 Customers and loyalty Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-CRM-001 | GET | /api/v1/customers | List customers (paged, filtered, sorted, scoped). | crm.customers:V | Query: page, page_size, sort, filter, q → 200 Page[CustomerListItem]; 401/403/422. |
| API-CRM-002 | GET | /api/v1/customers/{id} | Get one customers with lines and links. | crm.customers:V | → 200 CustomerRead; 404. |
| API-CRM-003 | POST | /api/v1/customers/{id}/merge | Merge action on customers. | crm.customers:M | MergeRequest (source ID, version where applicable, parameters) → 200 CustomerRead; 409 INVALID_STATE, 422. |
| API-CRM-004 | POST | /api/v1/customers/register | Register action on customers. | crm.customers:M | RegisterRequest (source ID, version where applicable, parameters) → 200 CustomerRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CRM-005 | GET | /api/v1/customers/{id}/history | Read-only view "history" of customers. | crm.customers:V | Query parameters → 200 HistoryResponse. |
| API-CRM-006 | GET | /api/v1/loyalty-rules | List loyalty rules (paged, filtered, sorted, scoped). | crm.loyalty_rules:V | Query: page, page_size, sort, filter, q → 200 Page[LoyaltyRuleListItem]; 401/403/422. |
| API-CRM-007 | POST | /api/v1/loyalty-rules | Create loyalty rules (draft for documents). | crm.loyalty_rules:C | LoyaltyRuleCreate → 201 LoyaltyRuleRead; 409 DUPLICATE_*, 422. |
| API-CRM-008 | GET | /api/v1/loyalty-rules/{id} | Get one loyalty rules with lines and links. | crm.loyalty_rules:V | → 200 LoyaltyRuleRead; 404. |
| API-CRM-009 | PATCH | /api/v1/loyalty-rules/{id} | Update loyalty rules (draft/editable fields only). | crm.loyalty_rules:U | LoyaltyRuleUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-CRM-010 | POST | /api/v1/loyalty-rules/{id}/publish | Publish action on loyalty rules. | crm.loyalty_rules:M | PublishRequest (source ID, version where applicable, parameters) → 200 LoyaltyRuleRead; 409 INVALID_STATE, 422. |
| API-CRM-011 | GET | /api/v1/loyalty-rules/{id}/history | Read-only view "history" of loyalty rules. | crm.loyalty_rules:V | Query parameters → 200 HistoryResponse. |
| API-CRM-012 | GET | /api/v1/point-events | List point events (paged, filtered, sorted, scoped). | crm.point_events:V | Query: page, page_size, sort, filter, q → 200 Page[PointEventListItem]; 401/403/422. |
| API-CRM-013 | GET | /api/v1/point-events/{id} | Get one point events with lines and links. | crm.point_events:V | → 200 PointEventRead; 404. |
| API-CRM-014 | POST | /api/v1/point-events/{id}/award | Award action on point events. | crm.point_events:M | AwardRequest (source ID, version where applicable, parameters) → 200 PointEventRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CRM-015 | POST | /api/v1/point-events/{id}/redeem | Redeem action on point events. | crm.point_events:M | RedeemRequest (source ID, version where applicable, parameters) → 200 PointEventRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CRM-016 | POST | /api/v1/point-events/{id}/reverse | Append a compensating event with the original reference and reason. | crm.point_events:M | ReverseRequest (source ID, version where applicable, reason) → 200 PointEventRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-CRM-017 | GET | /api/v1/consents | List consents (paged, filtered, sorted, scoped). | crm.consents:V | Query: page, page_size, sort, filter, q → 200 Page[ConsentListItem]; 401/403/422. |
| API-CRM-018 | POST | /api/v1/consents | Create consents (draft for documents). | crm.consents:C | ConsentCreate → 201 ConsentRead; 409 DUPLICATE_*, 422. |
| API-CRM-019 | GET | /api/v1/consents/{id} | Get one consents with lines and links. | crm.consents:V | → 200 ConsentRead; 404. |
| API-CRM-020 | PATCH | /api/v1/consents/{id} | Update consents (draft/editable fields only). | crm.consents:U | ConsentUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-CRM-021 | POST | /api/v1/consents/{id}/withdraw | Withdraw action on consents. | crm.consents:M | WithdrawRequest (source ID, version where applicable, parameters) → 200 ConsentRead; 409 INVALID_STATE, 422. |
| API-CRM-022 | GET | /api/v1/consents/{id}/history | Read-only view "history" of consents. | crm.consents:V | Query parameters → 200 HistoryResponse. |


### 15.15 M14 Pickup and delivery Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-DLV-001 | GET | /api/v1/channel-orders | List channel orders (paged, filtered, sorted, scoped). | dlv.channel_orders:V | Query: page, page_size, sort, filter, q → 200 Page[ChannelOrderListItem]; 401/403/422. |
| API-DLV-002 | POST | /api/v1/channel-orders | Create channel orders (draft for documents). | dlv.channel_orders:C | ChannelOrderCreate → 201 ChannelOrderRead; 409 DUPLICATE_*, 422. |
| API-DLV-003 | GET | /api/v1/channel-orders/{id} | Get one channel orders with lines and links. | dlv.channel_orders:V | → 200 ChannelOrderRead; 404. |
| API-DLV-004 | PATCH | /api/v1/channel-orders/{id} | Update channel orders (draft/editable fields only). | dlv.channel_orders:U | ChannelOrderUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-DLV-005 | POST | /api/v1/channel-orders/{id}/accept | Accept action on channel orders. | dlv.channel_orders:M | AcceptRequest (source ID, version where applicable, parameters) → 200 ChannelOrderRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-DLV-006 | POST | /api/v1/channel-orders/{id}/reject | Reject action on channel orders. | dlv.channel_orders:M | RejectRequest (source ID, version where applicable, reason) → 200 ChannelOrderRead; 409 INVALID_STATE, 422. |
| API-DLV-007 | GET | /api/v1/channel-orders/{id}/history | Read-only view "history" of channel orders. | dlv.channel_orders:V | Query parameters → 200 HistoryResponse. |
| API-DLV-008 | GET | /api/v1/pickup-queue | List pickup queue (paged, filtered, sorted, scoped). | dlv.pickup_queue:V | Query: page, page_size, sort, filter, q → 200 Page[PickupQueueListItem]; 401/403/422. |
| API-DLV-009 | POST | /api/v1/pickup-queue | Create pickup queue (draft for documents). | dlv.pickup_queue:C | PickupQueueCreate → 201 PickupQueueRead; 409 DUPLICATE_*, 422. |
| API-DLV-010 | GET | /api/v1/pickup-queue/{id} | Get one pickup queue with lines and links. | dlv.pickup_queue:V | → 200 PickupQueueRead; 404. |
| API-DLV-011 | PATCH | /api/v1/pickup-queue/{id} | Update pickup queue (draft/editable fields only). | dlv.pickup_queue:U | PickupQueueUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-DLV-012 | POST | /api/v1/pickup-queue/{id}/announce | Announce action on pickup queue. | dlv.pickup_queue:M | AnnounceRequest (source ID, version where applicable, parameters) → 200 PickupQueueRead; 409 INVALID_STATE, 422. |
| API-DLV-013 | POST | /api/v1/pickup-queue/{id}/collect | Collect action on pickup queue. | dlv.pickup_queue:M | CollectRequest (source ID, version where applicable, parameters) → 200 PickupQueueRead; 409 INVALID_STATE, 422. |
| API-DLV-014 | GET | /api/v1/pickup-queue/{id}/history | Read-only view "history" of pickup queue. | dlv.pickup_queue:V | Query parameters → 200 HistoryResponse. |
| API-DLV-015 | GET | /api/v1/dispatches | List dispatches (paged, filtered, sorted, scoped). | dlv.dispatches:V | Query: page, page_size, sort, filter, q → 200 Page[DispatcheListItem]; 401/403/422. |
| API-DLV-016 | POST | /api/v1/dispatches | Create dispatches (draft for documents). | dlv.dispatches:C | DispatcheCreate → 201 DispatcheRead; 409 DUPLICATE_*, 422. |
| API-DLV-017 | GET | /api/v1/dispatches/{id} | Get one dispatches with lines and links. | dlv.dispatches:V | → 200 DispatcheRead; 404. |
| API-DLV-018 | PATCH | /api/v1/dispatches/{id} | Update dispatches (draft/editable fields only). | dlv.dispatches:U | DispatcheUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-DLV-019 | POST | /api/v1/dispatches/{id}/release | Release action on dispatches. | dlv.dispatches:M | ReleaseRequest (source ID, version where applicable, parameters) → 200 DispatcheRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-DLV-020 | POST | /api/v1/dispatches/{id}/complete | Complete action on dispatches. | dlv.dispatches:M | CompleteRequest (source ID, version where applicable, parameters) → 200 DispatcheRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-DLV-021 | GET | /api/v1/dispatches/{id}/history | Read-only view "history" of dispatches. | dlv.dispatches:V | Query parameters → 200 HistoryResponse. |
| API-DLV-022 | GET | /api/v1/partner-settlements | List partner settlements (paged, filtered, sorted, scoped). | dlv.partner_settlements:V | Query: page, page_size, sort, filter, q → 200 Page[PartnerSettlementListItem]; 401/403/422. |
| API-DLV-023 | POST | /api/v1/partner-settlements | Create partner settlements (draft for documents). | dlv.partner_settlements:C | PartnerSettlementCreate → 201 PartnerSettlementRead; 409 DUPLICATE_*, 422. |
| API-DLV-024 | GET | /api/v1/partner-settlements/{id} | Get one partner settlements with lines and links. | dlv.partner_settlements:V | → 200 PartnerSettlementRead; 404. |
| API-DLV-025 | PATCH | /api/v1/partner-settlements/{id} | Update partner settlements (draft/editable fields only). | dlv.partner_settlements:U | PartnerSettlementUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-DLV-026 | POST | /api/v1/partner-settlements/{id}/reconcile | Reconcile action on partner settlements. | dlv.partner_settlements:M | ReconcileRequest (source ID, version where applicable, parameters) → 200 PartnerSettlementRead; 409 INVALID_STATE, 422. |
| API-DLV-027 | GET | /api/v1/partner-settlements/{id}/history | Read-only view "history" of partner settlements. | dlv.partner_settlements:V | Query parameters → 200 HistoryResponse. |


### 15.16 M15 Shift close and accounting Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-FIN-001 | GET | /api/v1/shifts | List shifts (paged, filtered, sorted, scoped). | fin.shifts:V | Query: page, page_size, sort, filter, q → 200 Page[ShiftListItem]; 401/403/422. |
| API-FIN-002 | GET | /api/v1/shifts/{id} | Get one shifts with lines and links. | fin.shifts:V | → 200 ShiftRead; 404. |
| API-FIN-003 | POST | /api/v1/shifts/{id}/close | Close action on shifts. | fin.shifts:M | CloseRequest (source ID, version where applicable, parameters) → 200 ShiftRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-FIN-004 | POST | /api/v1/shifts/start | Start action on shifts. | fin.shifts:M | StartRequest (source ID, version where applicable, parameters) → 200 ShiftRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-FIN-005 | GET | /api/v1/shifts/{id}/history | Read-only view "history" of shifts. | fin.shifts:V | Query parameters → 200 HistoryResponse. |
| API-FIN-006 | GET | /api/v1/cash-entries | List cash entries (paged, filtered, sorted, scoped). | fin.cash_entries:V | Query: page, page_size, sort, filter, q → 200 Page[CashEntrieListItem]; 401/403/422. |
| API-FIN-007 | GET | /api/v1/cash-entries/{id} | Get one cash entries with lines and links. | fin.cash_entries:V | → 200 CashEntrieRead; 404. |
| API-FIN-008 | POST | /api/v1/cash-entries/{id}/reverse | Append a compensating event with the original reference and reason. | fin.cash_entries:M | ReverseRequest (source ID, version where applicable, reason) → 200 CashEntrieRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-FIN-009 | POST | /api/v1/cash-entries/record | Record action on cash entries. | fin.cash_entries:M | RecordRequest (source ID, version where applicable, parameters) → 200 CashEntrieRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-FIN-010 | GET | /api/v1/closings | List closings (paged, filtered, sorted, scoped). | fin.closings:V | Query: page, page_size, sort, filter, q → 200 Page[ClosingListItem]; 401/403/422. |
| API-FIN-011 | POST | /api/v1/closings | Create closings (draft for documents). | fin.closings:C | ClosingCreate → 201 ClosingRead; 409 DUPLICATE_*, 422. |
| API-FIN-012 | GET | /api/v1/closings/{id} | Get one closings with lines and links. | fin.closings:V | → 200 ClosingRead; 404. |
| API-FIN-013 | PATCH | /api/v1/closings/{id} | Update closings (draft/editable fields only). | fin.closings:U | ClosingUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-FIN-014 | POST | /api/v1/closings/{id}/review | Review action on closings. | fin.closings:M | ReviewRequest (source ID, version where applicable, parameters) → 200 ClosingRead; 409 INVALID_STATE, 422. |
| API-FIN-015 | GET | /api/v1/closings/{id}/history | Read-only view "history" of closings. | fin.closings:V | Query parameters → 200 HistoryResponse. |
| API-FIN-016 | GET | /api/v1/journals | List journals (paged, filtered, sorted, scoped). | fin.journals:V | Query: page, page_size, sort, filter, q → 200 Page[JournalListItem]; 401/403/422. |
| API-FIN-017 | GET | /api/v1/journals/{id} | Get one journals with lines and links. | fin.journals:V | → 200 JournalRead; 404. |
| API-FIN-018 | POST | /api/v1/journals/{id}/export | Export action on journals. | fin.journals:M | ExportRequest (source ID, version where applicable, parameters) → 200 JournalRead / 202 job; 409 INVALID_STATE, 422. |


### 15.17 M16 Reporting and audit Endpoints


| API ID | Method | Endpoint URL | Description | Permission | Request / Response and Status Codes |
|---|---|---|---|---|---|
| API-RPT-001 | GET | /api/v1/report-runs | List report runs (paged, filtered, sorted, scoped). | rpt.report_runs:V | Query: page, page_size, sort, filter, q → 200 Page[ReportRunListItem]; 401/403/422. |
| API-RPT-002 | GET | /api/v1/report-runs/{id} | Get one report runs with lines and links. | rpt.report_runs:V | → 200 ReportRunRead; 404. |
| API-RPT-003 | POST | /api/v1/report-runs/run | Run action on report runs. | rpt.report_runs:M | RunRequest (source ID, version where applicable, parameters) → 200 ReportRunRead / 202 job; 409 INVALID_STATE, 422. |
| API-RPT-004 | GET | /api/v1/report-runs/{id}/history | Read-only view "history" of report runs. | rpt.report_runs:V | Query parameters → 200 HistoryResponse. |
| API-RPT-005 | GET | /api/v1/audit-events | List audit events (paged, filtered, sorted, scoped). | rpt.audit_events:V | Query: page, page_size, sort, filter, q → 200 Page[AuditEventListItem]; 401/403/422. |
| API-RPT-006 | GET | /api/v1/audit-events/{id} | Get one audit events with lines and links. | rpt.audit_events:V | → 200 AuditEventRead; 404. |
| API-RPT-007 | POST | /api/v1/audit-events/{id}/review | Review action on audit events. | rpt.audit_events:M | ReviewRequest (source ID, version where applicable, parameters) → 200 AuditEventRead; 409 INVALID_STATE, 422. |
| API-RPT-008 | GET | /api/v1/imports | List imports (paged, filtered, sorted, scoped). | rpt.imports:V | Query: page, page_size, sort, filter, q → 200 Page[ImportListItem]; 401/403/422. |
| API-RPT-009 | POST | /api/v1/imports | Create imports (draft for documents). | rpt.imports:C | ImportCreate → 201 ImportRead; 409 DUPLICATE_*, 422. |
| API-RPT-010 | GET | /api/v1/imports/{id} | Get one imports with lines and links. | rpt.imports:V | → 200 ImportRead; 404. |
| API-RPT-011 | PATCH | /api/v1/imports/{id} | Update imports (draft/editable fields only). | rpt.imports:U | ImportUpdate + row_version → 200; 409 STALE_VERSION/INVALID_STATE, 422. |
| API-RPT-012 | POST | /api/v1/imports/{id}/validate | Validate action on imports. | rpt.imports:M | ValidateRequest (source ID, version where applicable, parameters) → 200 ImportRead; 409 INVALID_STATE, 422. |
| API-RPT-013 | POST | /api/v1/imports/{id}/commit | Commit action on imports. | rpt.imports:M | CommitRequest (source ID, version where applicable, parameters) → 200 ImportRead; 409 INVALID_STATE / STALE_VERSION, 422. Idempotency-Key. |
| API-RPT-014 | GET | /api/v1/imports/{id}/history | Read-only view "history" of imports. | rpt.imports:V | Query parameters → 200 HistoryResponse. |
| API-RPT-015 | GET | /api/v1/device-jobs | List device jobs (paged, filtered, sorted, scoped). | rpt.device_jobs:V | Query: page, page_size, sort, filter, q → 200 Page[DeviceJobListItem]; 401/403/422. |
| API-RPT-016 | GET | /api/v1/device-jobs/{id} | Get one device jobs with lines and links. | rpt.device_jobs:V | → 200 DeviceJobRead; 404. |
| API-RPT-017 | POST | /api/v1/device-jobs/{id}/dispatch | Dispatch action on device jobs. | rpt.device_jobs:M | DispatchRequest (source ID, version where applicable, parameters) → 200 DeviceJobRead; 409 INVALID_STATE / APPROVAL_REQUIRED, 422. Idempotency-Key. |
| API-RPT-018 | POST | /api/v1/device-jobs/{id}/retry | Retry action on device jobs. | rpt.device_jobs:M | RetryRequest (source ID, version where applicable, parameters) → 200 DeviceJobRead; 409 INVALID_STATE, 422. Idempotency-Key. |
| API-RPT-019 | GET | /api/v1/device-jobs/{id}/history | Read-only view "history" of device jobs. | rpt.device_jobs:V | Query parameters → 200 HistoryResponse. |


### 15.18 Worked transaction for pickup A017

The following examples abbreviate internal IDs. PP01 sells two large lattes with one extra shot and a sandwich. A completed electronic payment unlocks preparation in the proposed prepay flow.

| Command | Request evidence | Expected effect |
|---|---|---|
| POST /api/v1/orders/open | Terminal, takeaway channel, business date and request key | Return the open order and pickup code A017. |
| POST /api/v1/order-lines/add | Order, variant, quantity, selected options, expected version | Save the selected drink and its options. Separate the customized drink from the standard drink. |
| POST /api/v1/checks/{id}/calculate | Check version and promotion eligibility | USD 11 subtotal, USD 1 discount, USD 10 due. |
| POST /api/v1/tenders/{id}/post | USD 4 cash, active shift, original tender key | USD 6 due and USD 4 added to the drawer. |
| POST /api/v1/payment-events/ingest | Verified USD 6 event with merchant reference | Mark matched tender once and queue receipt. |
| POST /api/v1/orders/{id}/submit | Order revision and stable send key | Bar receives two drinks and Kitchen receives one sandwich. |
| POST /api/v1/ticket-items/{id}/start | Current revision and preparation attempt key | First latte consumes 27 g of beans, second consumes 18 g. |
| POST /api/v1/handoffs/{id}/complete | Ready order, active user and pickup confirmation | One completed guest collection. |

## 16. Role and Permission Matrix


Module grants set upper limits. Outlet, shift, ownership, approval limits and resource rules in Section 16 further restrict commands.

### 16.1 Roles


| Code | Role | Description |
|---|---|---|
| ADM | Administrator | Assigned duties in outlet administration. |
| MENU | Menu manager | Assigned duties in menu and modifiers, prices, deals and charges. |
| WAIT | Server | Assigned duties in tables and guest service, pickup and delivery, menu and modifiers, order entry and fulfillment, checks, splitting and receipts, kitchen and barista display. |
| CASH | Cashier | Assigned duties in order entry and fulfillment, checks, splitting and receipts, menu and modifiers, tables and guest service, kitchen and barista display, payments and refunds, shift close and accounting, customers and loyalty, pickup and delivery, reporting and audit. |
| COOK | Station operator | Assigned duties in kitchen and barista display, order entry and fulfillment, recipes and batch preparation, waste and stock counts. |
| FIN | Finance officer | Assigned duties in payments and refunds, shift close and accounting, checks, splitting and receipts, reporting and audit, pickup and delivery. |
| CHEF | Recipe manager | Assigned duties in recipes and batch preparation, menu and modifiers, ingredients and outlet stock, waste and stock counts, kitchen and barista display. |
| STOCK | Stock controller | Assigned duties in ingredients and outlet stock, waste and stock counts, purchasing and branch transfers, recipes and batch preparation. |
| BUY | Purchasing officer | Assigned duties in purchasing and branch transfers, ingredients and outlet stock. |
| LEAD | Outlet supervisor | Assigned duties in customers and loyalty, prices, deals and charges, order entry and fulfillment, checks, splitting and receipts, payments and refunds, shift close and accounting, waste and stock counts, kitchen and barista display, purchasing and branch transfers, reporting and audit. |
| AUD | Business auditor | Assigned duties in reporting and audit, checks, splitting and receipts, shift close and accounting, ingredients and outlet stock, payments and refunds, kitchen and barista display. |
| SYS | Service worker | Assigned duties in outlet administration, menu and modifiers, prices, deals and charges, tables and guest service, order entry and fulfillment, kitchen and barista display, checks, splitting and receipts, payments and refunds, recipes and batch preparation, ingredients and outlet stock, purchasing and branch transfers, waste and stock counts, customers and loyalty, pickup and delivery, shift close and accounting, reporting and audit. |


### 16.2 Role-by-Module Permission Matrix


| Role | IAM | MNU | PRC | FLR | ORD | KDS | BIL | PAY | REC | INV | PUR | CNT | CRM | DLV | FIN | RPT |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Administrator | VCUM | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| Menu manager | — | VCUM | VCUM | — | — | — | — | — | — | — | — | — | — | — | — | — |
| Server | — | V | — | VCUM | VCUM | V | VM | — | — | — | — | — | — | VCUM | — | — |
| Cashier | — | V | — | VM | VCUM | V | VCUM | VCM | — | — | — | — | VM | VM | VM | VM |
| Station operator | — | — | — | — | V | VCUM | — | — | VM | — | — | VM | — | — | — | — |
| Finance officer | — | — | — | — | — | — | V | VCUM | — | — | — | — | — | V | VCUM | VM |
| Recipe manager | — | V | — | — | — | VM | — | — | VCUM | VM | — | VM | — | — | — | — |
| Stock controller | — | — | — | — | — | — | — | — | V | VCUM | VM | VCUM | — | — | — | — |
| Purchasing officer | — | — | — | — | — | — | — | — | — | V | VCUM | — | — | — | — | — |
| Outlet supervisor | — | — | VM | — | VM | VM | VM | VM | — | — | VM | VM | VCUM | — | VM | VM |
| Business auditor | — | — | — | — | — | V | V | V | — | V | — | — | — | — | V | VCUM |
| Service worker | V | V | V | V | V | VM | V | VM | VM | V | V | V | VM | V | V | VM |


**Permission catalogue.** The backend defines 224 permission codes (one per resource and action letter used by an endpoint). Examples: `bil.check_lines:C`, `bil.check_lines:M`, `bil.check_lines:U`, `bil.check_lines:V`, `bil.checks:C`, `bil.checks:M`. The full list is generated from the API inventory (Appendix D) and seeded by migration.

### 16.3 Resource scope

V permits reading, C creation, U changes to editable fields and M named commands. A module grant alone never authorizes a restricted action. Require the corresponding outlet, role, state and station assignment. Servers may change their active orders. Cashiers may collect on their own shifts. Bar and kitchen principals may update assigned tickets without seeing payer details. Managers approve only within configured limits.

### 16.4 Independent decisions

A cashier requests a restricted discount or refund. A different authorized supervisor records approval against the current amount and original transaction. Finance reconciles the provider outcome. The initial stock observer cannot independently resolve a material variance. An administrator cannot use configuration authority to bypass a cash or inventory review.

### 16.5 Workers and connected devices

A provider adapter may record authenticated external events. A display may acknowledge its assigned ticket. A printer agent may retrieve and update assigned jobs. None can create a discretionary refund. Expired pairing credentials prevent new work without deleting previous events.

## 17. Data Validation Rules


Require positive order quantities, valid menu size, all mandatory modifier cardinalities and compatible units. Reject an unavailable option and present a substitute for explicit approval. A dine-in order requires an active table session, takeaway needs a unique pickup reference and delivery requires authorized fulfillment details. Reject inconsistent child totals, zero batch yield, invalid exchange rates and tenders beyond the remaining amount except explicit cash change.

## 18. Error Handling


| Condition | System response | Staff action |
|---|---|---|
| Stale table or check | 409 with current revision | Reload, review the intervening round and retry only the intended change. |
| Missing modifier | 422 with affected group | Select one valid option before firing. |
| Station acknowledgment missing | Retain durable job and show warning | Check the destination, use the approved fallback and acknowledge the original order. |
| Ingredient shortage | Block the affected production start | Review physical availability, substitute with consent or cancel the affected line. |
| Payment uncertain | Keep unresolved tender reference | Use provider inquiry before requesting another payment. |
| Receipt output failed | Keep the posted receipt | Reprint using the same document reference. |

## 19. Security Requirements


Verify isolation with two merchants, multiple outlets, separate staff sessions and assigned production devices. Check the restricted fields in API responses as well as rendered views, printed receipts and exported files.

| SEC ID | Category | Attribute | Measurable Requirement Specification |
|---|---|---|---|
| SEC-01 | Authorization | Tenant boundary | Enforce merchant isolation in both database row policies and application authorization. |
| SEC-02 | Authorization | Outlet duty | Check active membership and outlet context before exposing checks, staff or stock records. |
| SEC-03 | Authorization | Drawer assignment | Require the correct terminal, open shift and currency before posting cash. |
| SEC-04 | Authorization | Station scope | Allow kitchen staff to see their assigned station items and preparation instructions only. |
| SEC-05 | Authorization | Approval separation | Enforce independent review for restricted refunds, price exceptions, material adjustments and till variances. |
| SEC-06 | Authorization | Cost masking | Exclude ingredient costs and margins from cashier and guest projections unless separately authorized. |
| SEC-07 | Authorization | Service identities | Limit each job worker to its event type and tenant and deny interactive override privileges. |
| SEC-08 | Authentication | Individual accounts | Attribute each staff action to one enrolled identity, including changes made at a shared terminal. |
| SEC-09 | Authentication | Elevated access | Require a second factor for privileged configuration, role changes and finance export administration. |
| SEC-10 | Authentication | Inactive terminal | Lock the unattended till after the configured idle time while preserving its server-side check. |
| SEC-11 | Authentication | Revocation | Invalidate active staff and device access after account suspension or device revocation. |
| SEC-12 | Integrity | Version checks | Reject stale order, recipe and check updates before writing downstream changes. |
| SEC-13 | Integrity | Operation keys | For each idempotent command reject reuse of the same key with altered business content. |
| SEC-14 | Integrity | Stock postings | Restrict changes to posted stock entries to linked compensating transactions. |
| SEC-15 | Integrity | Ticket source | Verify outlet, station assignment, source line and revision before starting or completing preparation. |
| SEC-16 | Integrity | Guest totals | Resolve authoritative prices, permitted discounts and taxes at the API boundary before payment. |
| SEC-17 | Payment | Provider authentication | Verify the origin, merchant, reference, amount, currency and unique provider event before application. |
| SEC-18 | Payment | Payment privacy | Keep sensitive payment credentials in the approved hosted payment environment. |
| SEC-19 | Payment | Uncertain outcomes | Require reference-based reconciliation before retrying a collection or refund of uncertain status. |
| SEC-20 | Payment | Refund eligibility | Protect the captured remainder under an atomic check including unresolved prior refunds. |
| SEC-21 | Privacy | Customer opt-in | Recheck the approved purpose and current contact preference before dispatching a promotion. |
| SEC-22 | Privacy | Delivery details | Expose delivery address and contact only to assigned staff while fulfilling the authorized purpose. |
| SEC-23 | Privacy | Pickup board | Publish no personal name or receipt secret on the public-facing ready screen. |
| SEC-24 | Storage | Private outputs | Authorize receipt and report retrieval on every request and expire temporary download grants. |
| SEC-25 | Storage | Retention | Apply approved retention periods by record class and preserve evidence under an active dispute. |
| SEC-26 | Operations | Connection security | Use authenticated encrypted transport for terminals, services and provider events. |
| SEC-27 | Operations | Credential handling | Inject secrets from the approved secret store and rehearse rotation before rollout. |
| SEC-28 | Operations | Log controls | Omit authentication secrets, reusable payment credentials and full customer contact details from system logs. |
| SEC-29 | Operations | Audit access | Log restricted report retrieval with staff, branch filters, event time and row count. |
| SEC-30 | Operations | Restore isolation | Prevent recovery drills from sending genuine payment requests, kitchen orders or customer notifications. |


## 20. Reporting Requirements


Reports state outlet scope, trading date, cutoff, time zone, service channel and currency. Treat sellable menu quantities, preparation attempts and collected amounts as separate measures. Gross revenue includes the original delivery sale, with platform fees reported separately.

### 20.1 Report Catalogue


| Report ID | Report Title | Domain | Mandatory Parameters | Output Columns and Aggregations |
|---|---|---|---|---|
| RPT-01 | Daily outlet sales | Checks, splitting and receipts | Authorized branches, local date interval and cutoff | outlet, trading date, channel, net sales, tax, service |
| RPT-02 | Menu mix | Order entry and fulfillment | Authorized branches, local date interval and cutoff | item, size, units, net proceeds, share |
| RPT-03 | Modifier uptake | Order entry and fulfillment | Authorized branches, local date interval and cutoff | option, eligible units, selected units, revenue |
| RPT-04 | Table turnover | Tables and guest service | Authorized branches, local date interval and cutoff | area, occupied minutes, completed parties, covers |
| RPT-05 | Station preparation time | Kitchen and barista display | Authorized branches, local date interval and cutoff | station, daypart, quantity, elapsed seconds |
| RPT-06 | Void and remake log | Kitchen and barista display | Authorized branches, local date interval and cutoff | station, reason, original, replacement, approver |
| RPT-07 | Tender reconciliation | Payments and refunds | Authorized branches, local date interval and cutoff | method, currency, applied, returned, unmatched |
| RPT-08 | Drawer variance | Shift close and accounting | Authorized branches, local date interval and cutoff | terminal, cashier, currency, expected, counted, variance |
| RPT-09 | Ingredient inventory | Ingredients and outlet stock | Authorized branches, local date interval and cutoff | ingredient, location, base unit, physical, available |
| RPT-10 | Reorder list | Ingredients and outlet stock | Authorized branches, local date interval and cutoff | stock code, base units, available, threshold |
| RPT-11 | Recipe cost and margin | Recipes and batch preparation | Authorized branches, local date interval and cutoff | variant, recognized sales, actual input cost, contribution |
| RPT-12 | Waste analysis | Waste and stock counts | Authorized branches, local date interval and cutoff | ingredient, station, reason, quantity, cost |
| RPT-13 | Count variance | Waste and stock counts | Authorized branches, local date interval and cutoff | location, ingredient, expected, counted, variance |
| RPT-14 | Purchase fulfillment | Purchasing and branch transfers | Authorized branches, local date interval and cutoff | supplier, order, ordered, delivered, pending |
| RPT-15 | Delivery remittance | Pickup and delivery | Authorized branches, local date interval and cutoff | partner, order, gross, fees, expected, received |
| RPT-16 | Loyalty movement | Customers and loyalty | Authorized branches, local date interval and cutoff | member, earned, redeemed, reversed, current balance |
| RPT-17 | Transfer discrepancies | Purchasing and branch transfers | Authorized branches, local date interval and cutoff | source, destination, ingredient, sent, received, in transit |
| RPT-18 | Manager exceptions | Reporting and audit | Authorized branches, local date interval and cutoff | action, source, initiator, approver, result |


### 20.2 Report Logic, Sources, Permissions and Currency Treatment


| Report ID | Formulas and logic | Source tables | Permission | Grouping and totals | Currency treatment |
|---|---|---|---|---|---|
| RPT-01 | Sum settled leaf checks less confirmed refunds. Exclude closed split parents and previews. | checks, check_lines, refunds | bil.checks:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-02 | Group fulfilled paid quantities by variant and channel. Show free remakes separately. | orders, order_lines, variants | ord.orders:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-03 | Divide distinct eligible drink units with a selected option by eligible units. Return unavailable for zero denominator. | line_options, order_lines | ord.line_options:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-04 | Count completed parties and total guest covers by area. Preserve session lineage across moves. | table_sessions, dining_tables | flr.table_sessions:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-05 | Measure start-to-ready seconds for completed items. Exclude queued cancellations and show p50 and p95. | tickets, ticket_items | kds.tickets:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-06 | Group one root item and its replacement chain by reason. Count actual starts separately from customer charges. | ticket_items, remakes, waste | kds.ticket_items:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-07 | Aggregate matched captures and confirmed refunds independently by provider reference before joining. | tenders, payment_events, refunds | pay.tenders:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-08 | Opening float plus signed cash entries yields expected. Counted less expected gives difference. | cash_entries, shifts, closings | fin.cash_entries:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-09 | Sum signed movements to cutoff by lot, excluding blocked lots from available quantity. | ingredients, lots, movements | inv.ingredients:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-10 | Compare eligible balances with base-unit minimums and show open supply separately. | ingredients, lots, movements | inv.ingredients:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-11 | Aggregate historical lot issues per sold item before joining net proceeds. Divide contribution by net proceeds when positive. | usage_events, lots, check_lines | rec.usage_events:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-12 | Value lost material at posted lot cost; distinguish already issued waste from new inventory deductions. | waste, lots, ticket_items | cnt.waste:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-13 | Compare the final accepted pass to cutoff, showing applied and pending corrections separately. | counts, count_lines, adjustments | cnt.counts:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-14 | Compare approved quantities with accepted and reversed receipt rows in one unit per ingredient. | purchase_orders, goods_receipts | pur.purchase_orders:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-15 | Compare gross less fees and confirmed credits with actual receipt. Flag unmatched references separately. | channel_orders, partner_settlements | dlv.channel_orders:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-16 | Sum signed point events by customer across authorized outlets using unique event IDs. | point_events, customers | crm.point_events:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-17 | Compare each outgoing line to confirmed arrival and unresolved quantity by transfer reference. | transfers, movements | pur.transfers:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |
| RPT-18 | Group approvals by source event and actor, with separate counts of rejected and applied decisions. | audit_events, overrides, refunds | rpt.audit_events:V | By branch and listed dimensions | Separate monetary columns by currency; display quantities in their base units. |


## 21. Integration Requirements


| ID | Interface | Contract and fallback |
|---|---|---|
| INT-01 | Payment service or QR adapter | Verify callbacks, support transaction lookup and reconcile refunds by original merchant reference. |
| INT-02 | Kitchen and bar displays | Deliver ordered revisions with per-device acknowledgment and replay protection. |
| INT-03 | Thermal printers and cash drawers | Pair by outlet. Print original references, record retries and restrict drawer opening to permitted activity. |
| INT-04 | Delivery partner | Map external item codes, option codes, promise time, idempotent order IDs and remittance statements. |
| INT-05 | Customer messaging | Check purpose and recipient permission before dispatch, record delivery outcome and prevent duplicate messages. |
| INT-06 | Accounting export | Balance receipts, fees, tax, inventory and reversal events by currency and source reference. |
| INT-07 | Private artifact storage | Store checksums and authorize receipt reprints and report downloads using current permissions. |

## 22. Acceptance Criteria


Use synthetic menu and customer data. For every acceptance test record the initiating action, visible result, resulting check, station revision, stock entries and any provider outcome. A passed transaction requires matching financial and operational evidence.

### 22.1 Functional Acceptance Criteria


| AC ID | Capability | Traces To | Measurable Acceptance Criterion |
|---|---|---|---|
| AC-001 | Assign each outlet its own trading-day cutoff and time zone | FR-001; BR-IAM-01 | With a 04:00 cutoff a 01:30 sale belongs to the preceding trading date. |
| AC-002 | Protect the historical outlet identity on receipts | FR-002; BR-IAM-01 | Changing the branch display name leaves the last signed-off daily report intact. |
| AC-003 | Pair a register to one approved outlet | FR-003; BR-IAM-02 | A terminal paired to PP01 cannot open a drawer at SR01. |
| AC-004 | Invalidate a retired terminal's active access | FR-004; BR-IAM-02 | Its next authenticated posting request is denied. |
| AC-005 | Disable active staff sessions after account suspension | FR-005 | The suspended cashier's next operation fails on both terminals. |
| AC-006 | Require a second factor for administrative work | FR-006 | Password-only access cannot change the outlet permissions. |
| AC-007 | Restrict staff duties by active outlet and role | FR-007 | A PP01 barista cannot read SR01 payment records. |
| AC-008 | Expire temporary cover at the configured instant | FR-008 | A cover period ending at 18:00 denies a request at exactly 18:00. |
| AC-009 | Publish bilingual menu names and a preparation destination | FR-009; BR-MNU-01 | A published latte appears in English and Khmer with the same item ID. |
| AC-010 | Keep retired dishes on historical checks | FR-010; BR-MNU-01 | Retiring a sandwich removes it from new orders and preserves past receipts. |
| AC-011 | Resolve the price and recipe for the selected size | FR-011; BR-MNU-02 | Selecting a large latte displays USD 3.00 and the large-cup recipe. |
| AC-012 | Prevent accidental substitutions between sizes | FR-012; BR-MNU-02 | A sold-out large variant leaves the available regular variant selectable. |
| AC-013 | Enforce minimum and maximum option counts before sending | FR-013 | A required one-of-one milk group rejects both zero and two selections. |
| AC-014 | Preserve display order for fast counter entry | FR-014 | The configured milk group appears before optional extras. |
| AC-015 | Carry the charged option and its ingredient changes into preparation | FR-015; BR-MNU-04 | One extra shot adds USD 0.50 and 9 g of coffee to the selected drink. |
| AC-016 | Replace the default ingredient when an alternative is selected | FR-016; BR-MNU-04 | Oat substitution removes 180 ml dairy and adds 180 ml oat drink. |
| AC-017 | Channel availability | FR-017 | A breakfast-only product is absent after its end time and a stale tablet cannot submit it. |
| AC-018 | Meal deal routing | FR-018 | A coffee and sandwich combo at USD 7 produces two station items, one USD 7 charge and one issue per prepared component. |
| AC-019 | Resolve a single effective price book by channel, outlet and time | FR-019; BR-PRC-01 | An 11:00 dine-in order cannot inherit a delivery-only price. |
| AC-020 | Reject overlapping rules with identical priority | FR-020; BR-PRC-01 | Two live USD counter books for the same period cannot both publish. |
| AC-021 | Apply one eligible offer to qualifying quantities under a declared stacking policy | FR-021; BR-PRC-02 | Two eligible drinks trigger one USD 1 basket discount. |
| AC-022 | Use a half-open promotional window | FR-022; BR-PRC-02 | An offer ending at 11:00 is excluded at exactly 11:00. |
| AC-023 | Calculate service charges using the configured discounted base | FR-023 | An illustrative 5% service charge on USD 10 is USD 0.50. |
| AC-024 | Separate inclusive tax from additional tax | FR-024 | An illustrative USD 11 tax-inclusive total at 10% yields USD 10 net and USD 1 tax. |
| AC-025 | Require independent approval above the cashier's discount ceiling | FR-025 | A USD 2 override with a USD 1 limit stays pending until approved. |
| AC-026 | Retain the exact before-and-after amounts | FR-026 | A USD 4 line reduced to USD 3 retains the USD 1 adjustment and its author. |
| AC-027 | Group tables by outlet and service area | FR-027; BR-FLR-01 | The terrace filter shows only tables assigned to that terrace. |
| AC-028 | Retire an empty area without removing table history | FR-028; BR-FLR-01 | A former terrace check still identifies its original area. |
| AC-029 | Serialize opening a table session across serving devices | FR-029; BR-FLR-02 | Two simultaneous starts on table T04 create one active service session. |
| AC-030 | Warn before seating more guests than configured capacity | FR-030; BR-FLR-02 | A party of five at a four-seat table requires acknowledgment. |
| AC-031 | Transfer an open party without reissuing sent food | FR-031 | Moving T04 to T08 preserves its lines and creates zero new kitchen tickets. |
| AC-032 | Combine compatible open sessions while preserving origin references | FR-032 | Merging two unpaid tables keeps both original session IDs in the history. |
| AC-033 | Assign individual items to guest seats for bill splitting | FR-033 | Moving one of two identical drinks to seat 2 leaves one drink on seat 1. |
| AC-034 | Retain unassigned shared items until explicitly allocated | FR-034 | A table cannot finish splitting while a shared dessert remains unallocated. |
| AC-035 | Support dine-in, takeaway and delivery with channel-specific required fields | FR-035; BR-ORD-01 | A takeaway order receives a pickup reference without requiring a dining table. |
| AC-036 | Send only unsent changes on the next submission | FR-036; BR-ORD-01 | Adding one cake to two previously sent drinks releases exactly one new preparation item. |
| AC-037 | Snapshot price, route and requested preparation for each order line | FR-037; BR-ORD-02 | Changing tomorrow's latte price leaves today's sent line at USD 3.00. |
| AC-038 | Preserve the original revision when editing sent food | FR-038; BR-ORD-02 | Changing one sent drink creates a linked amendment requiring station acknowledgment. |
| AC-039 | Persist each option separately from free-text instructions | FR-039 | An extra shot and a no-ice note appear distinctly on the station ticket. |
| AC-040 | Reject options belonging to another menu item | FR-040 | An espresso-only option cannot be attached to a sandwich. |
| AC-041 | Show completed and outstanding station items before handoff | FR-041 | One ready drink and one cooking sandwich show a partially ready order. |
| AC-042 | Record the person and time responsible for release | FR-042 | Repeating the same pickup confirmation leaves one completed handoff. |
| AC-043 | Payment and release sequence | FR-043 | A USD 10 prepay order with only USD 4 applied releases zero tickets. The matched USD 6 completion permits one release. |
| AC-044 | Special preparation notes | FR-044 | A flagged note appears on the assigned station revision and remains pending until acknowledged by a staff member. |
| AC-045 | Route drinks and hot food to distinct assigned preparation stations | FR-045; BR-KDS-01 | A latte reaches Bar and a sandwich reaches Kitchen with the same order number. |
| AC-046 | Use an approved fallback route when the display is unavailable | FR-046; BR-KDS-01 | One failed display delivery queues a single fallback print or supervisor alert. |
| AC-047 | Deduplicate ticket dispatch by order, station and send revision | FR-047; BR-KDS-02 | Repeating the same send three times leaves one logical ticket per station. |
| AC-048 | Retain elapsed preparation time across screen refresh | FR-048; BR-KDS-02 | A ticket started at 10:00 and finished at 10:06 shows six minutes. |
| AC-049 | Commit one preparation start and one ingredient issue per item revision | FR-049; BR-KDS-03 | Two devices starting the same latte deduct its ingredients once. |
| AC-050 | Distinguish cancellation before preparation from disposal after start | FR-050; BR-KDS-03 | An untouched cancelled drink has zero issue and a started discarded drink has one recorded loss. |
| AC-051 | Link a replacement to its original preparation item and reason | FR-051 | A remake creates one replacement ticket item and no new customer charge. |
| AC-052 | Charge inventory for actual replacement consumption | FR-052 | Two completed preparations of an 18 g drink consume 36 g in total. |
| AC-053 | Prep delay escalation | FR-053 | A 10:00 send acknowledged at 10:02 and ready at 10:08 shows two minutes to acknowledgment and eight minutes total. |
| AC-054 | Recover missed station work | FR-054 | After a fallback print is acknowledged, reconnecting the screen preserves the original send reference and does not create a second order. |
| AC-055 | Recalculate amounts from server-side line and pricing snapshots | FR-055; BR-BIL-01 | Two USD 3 lattes, one USD 0.50 extra shot and one USD 4.50 sandwich total USD 11 before discount. |
| AC-056 | Block closure while any unapplied balance remains | FR-056; BR-BIL-01 | A USD 10 bill with USD 4 settled remains open for USD 6. |
| AC-057 | Allocate each ordered quantity once across active checks | FR-057; BR-BIL-02 | A line for two drinks split one each cannot support a third allocation. |
| AC-058 | Distribute order discounts without losing the final minor unit | FR-058; BR-BIL-02 | Three shares of USD 1 discount sum exactly to USD 1. |
| AC-059 | Split an open check by guest, selected item or amount | FR-059; BR-BIL-03 | Splitting USD 10 equally three ways yields USD 3.33, USD 3.33 and USD 3.34. |
| AC-060 | Protect paid portions from reassignment | FR-060; BR-BIL-03 | A settled child check cannot be merged into another open balance. |
| AC-061 | Generate one numbered final receipt for each settled check | FR-061 | A receipt preview cannot consume a final receipt number. |
| AC-062 | Reprint a historical receipt without posting another tender | FR-062 | Two reprints retain the same number and zero additional cash movements. |
| AC-063 | Complimentary item | FR-063 | A fully comped USD 3 latte contributes zero guest proceeds but retains its 18 g coffee issue. |
| AC-064 | Close split parents | FR-064 | Three child payments of USD 3.33, 3.33 and 3.34 report USD 10 once and release the shared table. |
| AC-065 | Settle a check using a combination of verified tenders | FR-065; BR-PAY-01 | USD 4 cash and USD 6 verified QR settle USD 10 with no balance. |
| AC-066 | Separate cash received from cash applied | FR-066; BR-PAY-01 | USD 12 tendered on a USD 10 bill returns USD 2 change. |
| AC-067 | Authenticate provider events and match merchant, amount and currency | FR-067; BR-PAY-02 | A verified USD 5 event cannot complete a USD 6 QR intent. |
| AC-068 | Record a successful callback only once | FR-068; BR-PAY-02 | Three identical callbacks post one applied amount and one settlement reference. |
| AC-069 | Cap approved refunds by the remaining captured amount | FR-069; BR-PAY-03 | A USD 6 tender with a prior USD 2 refund has USD 4 available. |
| AC-070 | Keep financial refunds independent of ingredient returns | FR-070; BR-PAY-03 | Refunding a served latte creates no positive milk or bean movement. |
| AC-071 | Snapshot the authorized conversion rate with each foreign tender | FR-071 | USD 10 at illustrative KHR 4000 per USD is KHR 40000. |
| AC-072 | Preserve transaction rate after subsequent currency changes | FR-072 | An updated rate of 4100 leaves the original KHR 40000 receipt unchanged. |
| AC-073 | Version recipes before changing their ingredient requirements | FR-073; BR-REC-01 | A sent latte using revision 1 retains its 18 g requirement after revision 2 is published. |
| AC-074 | Prevent two effective recipes for the same variant and preparation time | FR-074; BR-REC-01 | Overlapping live recipe versions cannot publish. |
| AC-075 | Convert each recipe component to the ingredient's base unit | FR-075; BR-REC-02 | A component recorded as 0.180 L deducts 180 ml per serving. |
| AC-076 | Reject an incompatible unit without an approved conversion | FR-076; BR-REC-02 | A milk recipe cannot silently convert grams to ml. |
| AC-077 | Consume source lots and create the actual prepared yield together | FR-077 | A syrup batch yielding 900 ml creates exactly 900 ml available for use. |
| AC-078 | Use actual yield to calculate the prepared unit cost | FR-078 | USD 4.50 total cost over 900 ml produces USD 0.005 per ml. |
| AC-079 | Apply the frozen recipe and selected substitutions at preparation start | FR-079; BR-REC-04 | Two 18 g lattes plus one 9 g extra shot consume 45 g of beans. |
| AC-080 | Reverse only an authorized unconsumed issue | FR-080; BR-REC-04 | A proven duplicate manual issue of 18 g is corrected by one linked positive 18 g movement. |
| AC-081 | Track each ingredient in its designated base unit and purchase pack size | FR-081; BR-INV-01 | Receiving two 1 kg coffee bags creates 2000 g of beans. |
| AC-082 | Flag available stock at or below its configured reorder point | FR-082; BR-INV-01 | At 1955 g available and a 2000 g threshold the ingredient appears for replenishment. |
| AC-083 | Allocate eligible lots in earliest-expiry order with a stable tie-breaker | FR-083; BR-INV-02 | A 20 g issue uses the earlier eligible lot before a later one. |
| AC-084 | Exclude quarantined or expired lots from allocation | FR-084; BR-INV-02 | A quarantined 500 g bag contributes zero available grams. |
| AC-085 | Append signed movements for receipts, usage, transfer, waste and approved adjustments | FR-085 | A 2000 g receipt less 45 g usage leaves 1955 g before other movements. |
| AC-086 | Preserve original movements when correcting an error | FR-086 | Reversal of a mistaken 5 g issue retains both entries and restores 5 g. |
| AC-087 | Separate store, prep, quarantine and transit balances | FR-087 | A stockroom receipt leaves the bar bin unchanged until transfer. |
| AC-088 | Prevent retirement while any ingredient balance remains | FR-088 | A location with 1 ml remaining cannot be retired. |
| AC-089 | Require an approved supplier for new purchase commitments | FR-089; BR-PUR-01 | A suspended supplier is excluded from new orders. |
| AC-090 | Retain historic delivery references after suspension | FR-090; BR-PUR-01 | An existing receipt still displays the supplier used when accepted. |
| AC-091 | Authorize order quantities and prices before receiving | FR-091; BR-PUR-02 | An unapproved order cannot receive stock. |
| AC-092 | Track outstanding quantities after partial receipt | FR-092; BR-PUR-02 | Ten coffee bags ordered and six accepted leave four outstanding. |
| AC-093 | Post received ingredients and cost by accepted quantity and pack conversion | FR-093 | Two accepted USD 12 bags of 1 kg each create 2000 g valued at USD 24. |
| AC-094 | Deduplicate supplier delivery references within a merchant | FR-094 | Replaying one delivery note cannot create a second stock receipt. |
| AC-095 | Track stock between dispatch and destination acceptance | FR-095 | Sending 1000 g decreases the origin by 1000 g and increases transit by 1000 g. |
| AC-096 | Keep unresolved differences visible at the destination | FR-096 | Receiving 950 g from 1000 g leaves a 50 g discrepancy for investigation. |
| AC-097 | Distinguish unissued stock waste from ingredients already consumed in preparation | FR-097; BR-CNT-01 | Logging a discarded prepared latte records loss without issuing its ingredients twice. |
| AC-098 | Require a reason and unit for spoilage | FR-098; BR-CNT-01 | A 50 ml milk write-off missing a reason cannot post. |
| AC-099 | Preserve a count snapshot and isolate movements after its cutoff | FR-099; BR-CNT-02 | A transfer received after cutoff is absent from the original book balance. |
| AC-100 | Hide expected quantities from blind counters | FR-100; BR-CNT-02 | A counting clerk cannot see expected grams before submission. |
| AC-101 | Calculate variance as observed less expected in the base unit | FR-101 | 1945 g counted against 1955 g expected produces a minus 10 g variance. |
| AC-102 | Track a second observation separately from the original | FR-102 | A recount creates pass 2 and keeps pass 1 visible to the reviewer. |
| AC-103 | Require independent authorization for a stock correction | FR-103 | A requester cannot approve their own minus 10 g correction. |
| AC-104 | Post one adjustment against an approved variance | FR-104 | Replaying the correction leaves the final balance at 1945 g. |
| AC-105 | Allow anonymous sales without forcing loyalty enrollment | FR-105; BR-CRM-01 | A guest check completes without a customer ID. |
| AC-106 | Review possible duplicates before merging customer profiles | FR-106; BR-CRM-01 | Two matching phone numbers never trigger automatic point transfers. |
| AC-107 | Define eligible net spend and award rounding by program version | FR-107; BR-CRM-02 | An illustrative one point per whole USD on USD 10 eligible spend earns 10 points. |
| AC-108 | Exclude service charge and tax when the program specifies net food value | FR-108; BR-CRM-02 | A USD 10 food bill plus USD 0.50 service still earns 10 fixture points. |
| AC-109 | Record award and redemption events once per business reference | FR-109 | Two settlement notifications for one eligible USD 10 check yield 10 points total. |
| AC-110 | Reverse the appropriate points after a partial refund | FR-110 | Refunding USD 4 of the example eligible USD 10 reverses four points. |
| AC-111 | Separate pickup notices from promotional opt-ins | FR-111 | A marketing opt-out leaves an independently requested pickup notice eligible. |
| AC-112 | Verify current permission at dispatch | FR-112 | A queued promotional message is suppressed if consent was withdrawn. |
| AC-113 | Deduplicate external orders using outlet, channel and partner reference | FR-113; BR-DLV-01 | Two arrivals of EXT17 create one internal order. |
| AC-114 | Confirm availability and totals before accepting partner fulfillment | FR-114; BR-DLV-01 | An unmapped menu code enters review without firing a ticket. |
| AC-115 | Show a pickup reference without exposing guest details | FR-115; BR-DLV-02 | The public board shows A017 and no phone number or full name. |
| AC-116 | Remove collected orders promptly from the ready list | FR-116; BR-DLV-02 | Completing pickup A017 leaves zero active announcements for that order. |
| AC-117 | Record courier handoff separately from delivery completion | FR-117 | One courier pickup changes the order to dispatched and delivery proof closes it. |
| AC-118 | Limit address visibility to authorized delivery staff | FR-118 | A kitchen station response omits address and phone fields. |
| AC-119 | Record platform fees separately from gross food sales | FR-119; BR-DLV-04 | USD 20 gross less USD 3 platform fee yields USD 17 expected remittance. |
| AC-120 | Flag missing or short provider settlement | FR-120; BR-DLV-04 | USD 16 received against USD 17 expected opens a USD 1 exception. |
| AC-121 | Restrict a register and currency to one open drawer session | FR-121; BR-FIN-01 | Two simultaneous shift starts for the same USD till produce one open shift. |
| AC-122 | Preserve outlet trading date across a midnight shift | FR-122; BR-FIN-01 | A 01:30 transaction remains on the designated prior business date. |
| AC-123 | Post signed movements for cash sales, refunds, payouts and drops | FR-123; BR-FIN-02 | A USD 4 cash portion increases expected cash by USD 4. |
| AC-124 | Exclude verified QR tenders from physical drawer amounts | FR-124; BR-FIN-02 | The USD 6 QR portion has zero effect on counted notes. |
| AC-125 | Calculate drawer difference using cash movements and opening float | FR-125; BR-FIN-03 | USD 50 opening plus USD 4 cash less USD 2 payout gives USD 52 expected and USD 51 counted gives minus USD 1. |
| AC-126 | Keep unexplained differences open for review | FR-126; BR-FIN-03 | A cashier cannot close their own unresolved shortage without the required disposition. |
| AC-127 | Balance each accounting export event within one currency | FR-127 | A USD 10 sale posts USD 4 drawer cash and USD 6 clearing against USD 10 sales. |
| AC-128 | Preserve event identifiers on repeated exports | FR-128 | Re-exporting a trading day retains all original journal IDs. |
| AC-129 | Apply the assigned outlet and cost-visibility policy to reports | FR-129; BR-RPT-01 | A single-branch viewer cannot include another outlet's sales. |
| AC-130 | Retain filter and cutoff evidence for a saved report | FR-130; BR-RPT-01 | A later refund changes a new run while the earlier snapshot remains reproducible. |
| AC-131 | Log changes to prices, recipes, comps, voids, refunds and approvals | FR-131; BR-RPT-02 | One supervisor comp records initiator, approver, amount and reason. |
| AC-132 | Avoid storing payment credentials in audit detail | FR-132; BR-RPT-02 | A test export contains zero full payment secrets or reusable tokens. |
| AC-133 | Stage menu, recipe and opening inventory data before live activation | FR-133 | A recipe with a missing ingredient blocks its affected import batch. |
| AC-134 | Preserve stable source keys on replay | FR-134 | Reimporting ten identical menu records adds zero duplicates. |
| AC-135 | Queue station and receipt output durably alongside the source transaction | FR-135 | A printer outage leaves a recoverable job for a completed sale. |
| AC-136 | Retry output without repeating a business event | FR-136 | Reprinting a station ticket creates no new recipe issue or charge. |


### 22.2 Non-Functional and Security Acceptance Criteria


| AC ID | Capability | Traces To | Measurable Acceptance Criterion |
|---|---|---|---|
| AC-NFR-01 | Performance: Concurrent users | NFR-01 | Proposed pilot load is 30 active tills, 20 service tablets and 20 station screens across five outlets for 30 minutes, with fewer than 1% server errors. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-02 | Performance: Large dataset handling | NFR-02 | With 2 million historical checks and 10 million order lines, exact receipt lookup completes within 1 second at p95. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-03 | Performance: Menu browsing | NFR-03 | Load a cached 300-item outlet menu within 1.5 seconds at p95 on the approved terminal. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-04 | Performance: Basket totals | NFR-04 | Recalculate 25 lines with options, offers and service charges within 500 ms at p95. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-05 | Performance: Station delivery | NFR-05 | Display a committed send on every connected destination within 2 seconds at p95 under pilot load. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-06 | Performance: Cash checkout | NFR-06 | Commit a ten-line cash transaction within 2 seconds at p95, excluding paper output. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-07 | Performance: Close report | NFR-07 | Calculate a 1,000-entry register summary within 5 seconds at p95. Verified by: Load test (k6/Locust) on the reference dataset; results recorded per endpoint. |
| AC-NFR-08 | Availability: Trading availability | NFR-08 | Proposed monthly availability is 99.5% for ordering, preparation acknowledgment and settlement during scheduled trading hours. Verified by: Monitoring report over a 30-day pilot. |
| AC-NFR-09 | Availability: Printer fault | NFR-09 | A disconnected printer shall leave every posted receipt retrievable throughout a 30-minute fault drill. Verified by: Monitoring report over a 30-day pilot. |
| AC-NFR-10 | Reliability: Kitchen replay | NFR-10 | One hundred identical submit retries produce one logical ticket per required station and revision. Verified by: Fault-injection and restore tests. |
| AC-NFR-11 | Reliability: Concurrent editing | NFR-11 | In 50 simultaneous line-edit pairs, preserve one valid revision and show a conflict for each stale write. Verified by: Fault-injection and restore tests. |
| AC-NFR-12 | Reliability: Prep event replay | NFR-12 | One hundred replays of the same production start yield one set of component issues. Verified by: Fault-injection and restore tests. |
| AC-NFR-13 | Reliability: Callback replay | NFR-13 | Repeated delivery of one payment success 100 times yields one posted tender. Verified by: Fault-injection and restore tests. |
| AC-NFR-14 | Reliability: Open shift recovery | NFR-14 | Recover pending checks and their current station status within 60 seconds after terminal reconnection on the pilot network. Verified by: Fault-injection and restore tests. |
| AC-NFR-15 | Reliability: Partial payment | NFR-15 | Across 20 injected disconnects between tenders, recover each previously applied amount and the exact unpaid remainder. Verified by: Fault-injection and restore tests. |
| AC-NFR-16 | Scalability: Peak ordering | NFR-16 | At twice the reference ordering load with extra workers, station delivery stays below 4 seconds at p95. Verified by: Scale-out test adding API replicas. |
| AC-NFR-17 | Maintainability: Menu revisions | NFR-17 | Run fixed-price, modifier, combo, recipe substitution and historical reprint fixtures on every price-engine release. Verified by: CI quality gates and code review checklist. |
| AC-NFR-18 | Maintainability: Schema upgrades | NFR-18 | Rehearse forward migration and roll back to a compatible recovery point using a prior-release copy before launch. Verified by: CI quality gates and code review checklist. |
| AC-NFR-19 | Usability: Counter speed | NFR-19 | Four of five trained cashiers enter two modified drinks and a sandwich and settle cash within 60 seconds. Verified by: UAT timed tasks with 5 trained users. |
| AC-NFR-20 | Usability: Bar task | NFR-20 | Five pilot baristas can identify the extra-shot drink and its milk selection in ten mixed tickets without opening the financial check. Verified by: UAT timed tasks with 5 trained users. |
| AC-NFR-21 | Usability: Table service | NFR-21 | Four of five trained servers move a party and add one round within 45 seconds without resending the first round. Verified by: UAT timed tasks with 5 trained users. |
| AC-NFR-22 | Accessibility: Keyboard | NFR-22 | Complete menu search, modifier choice, payment and reprint using keyboard navigation alone. Verified by: axe automated scan and manual keyboard review. |
| AC-NFR-23 | Accessibility: Status | NFR-23 | Display text labels alongside color for pending, preparing, ready, late and cancelled items. Verified by: axe automated scan and manual keyboard review. |
| AC-NFR-24 | Accessibility: Touch controls | NFR-24 | Use a proposed minimum 44 by 44 CSS pixel target for primary station and checkout actions on supported touch screens. Verified by: axe automated scan and manual keyboard review. |
| AC-NFR-25 | Compatibility: Browser matrix | NFR-25 | Verify checkout and shift close on the approved desktop browsers and service tablet configuration before release. Verified by: Cross-browser and device test matrix. |
| AC-NFR-26 | Compatibility: Output devices | NFR-26 | Print ten bilingual test receipts and ten station slips without clipping modifier text or totals on each approved paper width. Verified by: Cross-browser and device test matrix. |
| AC-NFR-27 | Localization: Khmer display | NFR-27 | A native reviewer verifies 30 menu labels, ten preparation notes and three bilingual receipt examples. Verified by: Visual regression with Khmer sample set; native review. |
| AC-NFR-28 | Localization: Business date | NFR-28 | Apply the outlet cutoff correctly to tests one second before, exactly at and one second after local rollover. Verified by: Visual regression with Khmer sample set; native review. |
| AC-NFR-29 | Localization: Currencies | NFR-29 | Reproduce both tender and settlement amounts with the stored rate on all dual-currency fixtures. Verified by: Visual regression with Khmer sample set; native review. |
| AC-NFR-30 | Data: Unit arithmetic | NFR-30 | One thousand 0.001 kg inputs yield exactly 1000 g in an ingredient measured in grams. Verified by: Schema CI check and unit tests. |
| AC-NFR-31 | Data: Rounding | NFR-31 | All three-way split fixtures reconcile child amounts to the source check with zero unassigned minor units. Verified by: Schema CI check and unit tests. |
| AC-NFR-32 | Data: Recipe lineage | NFR-32 | Resolve each of 50 sampled issues to the frozen recipe or the corresponding batch, plus its consumed lot. Verified by: Schema CI check and unit tests. |
| AC-NFR-33 | Data: Import replay | NFR-33 | Reprocessing 5,000 unchanged menu and inventory records adds zero duplicate master records. Verified by: Schema CI check and unit tests. |
| AC-NFR-34 | Privacy: Kitchen projection | NFR-34 | All kitchen responses exclude addresses, contact numbers, loyalty balances and payment credentials. Verified by: Access review and log inspection. |
| AC-NFR-35 | Privacy: Public pickup | NFR-35 | In all pilot pickup fixtures expose only the public code and operational collection state. Verified by: Access review and log inspection. |
| AC-NFR-36 | Auditability: Exceptions | NFR-36 | Trace each of 30 sampled voids, remakes and restricted discounts to an actor, reason and source revision. Verified by: Audit coverage test per event type. |
| AC-NFR-37 | Auditability: Tender evidence | NFR-37 | Link every submitted refund in the acceptance dataset to a verified source tender and remaining refundable balance. Verified by: Audit coverage test per event type. |
| AC-NFR-38 | Operability: Station backlog | NFR-38 | Alert the expediter when an online destination has failed to acknowledge a send for the proposed 30-second threshold. Verified by: Dashboard and alert test. |
| AC-NFR-39 | Operability: Payment uncertainty | NFR-39 | Alert finance within five minutes after the agreed pending-payment age threshold is exceeded. Verified by: Dashboard and alert test. |
| AC-NFR-40 | Operability: Stock drift | NFR-40 | Rebuild balances daily from signed stock entries and report every discrepancy by outlet and lot. Verified by: Dashboard and alert test. |
| AC-NFR-41 | Backup: Recovery point | NFR-41 | Proposed recovery point is at most 15 minutes of database changes, tested with an isolated recovery exercise. Verified by: Monthly restore test record. |
| AC-NFR-42 | Backup: Recovery time | NFR-42 | Restore open orders, prior checks and private receipt artifacts within four hours in the pilot exercise. Verified by: Monthly restore test record. |
| AC-NFR-43 | Deployment: Branch readiness | NFR-43 | Require one test order for each active route, one refund, one interrupted print and one till close before live sales. Verified by: Image scan and deployment rehearsal. |
| AC-NFR-44 | Portability: On-premises test | NFR-44 | Install on a clean approved Docker host and complete a local-network counter-to-kitchen transaction. Verified by: On-premises install rehearsal. |
| AC-NFR-45 | Supportability: Trace lookup | NFR-45 | Locate a disputed check, its ticket revisions and payment references within five minutes using a receipt identifier. Verified by: Error trace exercise. |
| AC-SEC-01 | Authorization: Tenant boundary | SEC-01 | Enforce merchant isolation in both database row policies and application authorization. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-02 | Authorization: Outlet duty | SEC-02 | Check active membership and outlet context before exposing checks, staff or stock records. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-03 | Authorization: Drawer assignment | SEC-03 | Require the correct terminal, open shift and currency before posting cash. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-04 | Authorization: Station scope | SEC-04 | Allow kitchen staff to see their assigned station items and preparation instructions only. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-05 | Authorization: Approval separation | SEC-05 | Enforce independent review for restricted refunds, price exceptions, material adjustments and till variances. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-06 | Authorization: Cost masking | SEC-06 | Exclude ingredient costs and margins from cashier and guest projections unless separately authorized. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-07 | Authorization: Service identities | SEC-07 | Limit each job worker to its event type and tenant and deny interactive override privileges. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-08 | Authentication: Individual accounts | SEC-08 | Attribute each staff action to one enrolled identity, including changes made at a shared terminal. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-09 | Authentication: Elevated access | SEC-09 | Require a second factor for privileged configuration, role changes and finance export administration. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-10 | Authentication: Inactive terminal | SEC-10 | Lock the unattended till after the configured idle time while preserving its server-side check. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-11 | Authentication: Revocation | SEC-11 | Invalidate active staff and device access after account suspension or device revocation. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-12 | Integrity: Version checks | SEC-12 | Reject stale order, recipe and check updates before writing downstream changes. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-13 | Integrity: Operation keys | SEC-13 | For each idempotent command reject reuse of the same key with altered business content. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-14 | Integrity: Stock postings | SEC-14 | Restrict changes to posted stock entries to linked compensating transactions. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-15 | Integrity: Ticket source | SEC-15 | Verify outlet, station assignment, source line and revision before starting or completing preparation. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-16 | Integrity: Guest totals | SEC-16 | Resolve authoritative prices, permitted discounts and taxes at the API boundary before payment. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-17 | Payment: Provider authentication | SEC-17 | Verify the origin, merchant, reference, amount, currency and unique provider event before application. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-18 | Payment: Payment privacy | SEC-18 | Keep sensitive payment credentials in the approved hosted payment environment. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-19 | Payment: Uncertain outcomes | SEC-19 | Require reference-based reconciliation before retrying a collection or refund of uncertain status. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-20 | Payment: Refund eligibility | SEC-20 | Protect the captured remainder under an atomic check including unresolved prior refunds. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-21 | Privacy: Customer opt-in | SEC-21 | Recheck the approved purpose and current contact preference before dispatching a promotion. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-22 | Privacy: Delivery details | SEC-22 | Expose delivery address and contact only to assigned staff while fulfilling the authorized purpose. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-23 | Privacy: Pickup board | SEC-23 | Publish no personal name or receipt secret on the public-facing ready screen. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-24 | Storage: Private outputs | SEC-24 | Authorize receipt and report retrieval on every request and expire temporary download grants. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-25 | Storage: Retention | SEC-25 | Apply approved retention periods by record class and preserve evidence under an active dispute. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-26 | Operations: Connection security | SEC-26 | Use authenticated encrypted transport for terminals, services and provider events. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-27 | Operations: Credential handling | SEC-27 | Inject secrets from the approved secret store and rehearse rotation before rollout. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-28 | Operations: Log controls | SEC-28 | Omit authentication secrets, reusable payment credentials and full customer contact details from system logs. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-29 | Operations: Audit access | SEC-29 | Log restricted report retrieval with staff, branch filters, event time and row count. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |
| AC-SEC-30 | Operations: Restore isolation | SEC-30 | Prevent recovery drills from sending genuine payment requests, kitchen orders or customer notifications. Verified by: ASVS 5.0 L2 checklist item review, automated security tests and penetration test report. |


## 23. Test Scenarios (Given-When-Then)


Use independent clients for concurrency tests, a controllable test clock and known starting lot balances. Capture both original and replayed operation keys. The scenarios describe verification to perform during implementation and pilot.
In addition to the scenarios below, every acceptance criterion in Section 22 is executed as an acceptance test case with ID AT-NNN equal to its AC number (e.g. AT-045 verifies AC-045 and FR-045); the traceability matrix lists both.

### 23.1 Outlet administration


**TS-001 — Assign each outlet its own trading-day cutoff and time zone** (Positive; traces: FR-001; BR-IAM-01)

GIVEN the administrator is assigned to PP01 and the relevant outlets records are in scope,  
WHEN the user attempts to assign each outlet its own trading-day cutoff and time zone,  
THEN With a 04:00 cutoff a 01:30 sale belongs to the preceding trading date.

**TS-002 — Pair a register to one approved outlet** (Negative; traces: FR-003; BR-IAM-02)

GIVEN the administrator is assigned to PP01 and the relevant terminals records are in scope,  
WHEN the user attempts to pair a register to one approved outlet,  
THEN A terminal paired to PP01 cannot open a drawer at SR01.

**TS-003 — Disable active staff sessions after account suspension** (Negative; traces: FR-005; no rule)

GIVEN the administrator is assigned to PP01 and the relevant users records are in scope,  
WHEN the user attempts to disable active staff sessions after account suspension,  
THEN The suspended cashier's next operation fails on both terminals.

**TS-004 — Restrict staff duties by active outlet and role** (Negative; traces: FR-007; no rule)

GIVEN the administrator is assigned to PP01 and the relevant grants records are in scope,  
WHEN the user attempts to restrict staff duties by active outlet and role,  
THEN A PP01 barista cannot read SR01 payment records.

### 23.2 Menu and modifiers


**TS-005 — Publish bilingual menu names and a preparation destination** (Positive; traces: FR-009, FR-018; BR-MNU-01)

GIVEN the menu manager is assigned to PP01 and the relevant menu items records are in scope,  
WHEN the user attempts to publish bilingual menu names and a preparation destination,  
THEN A published latte appears in English and Khmer with the same item ID.

**TS-006 — Resolve the price and recipe for the selected size** (Calculation; traces: FR-011; BR-MNU-02)

GIVEN the menu manager is assigned to PP01 and the relevant variants records are in scope,  
WHEN the user attempts to resolve the price and recipe for the selected size,  
THEN Selecting a large latte displays USD 3.00 and the large-cup recipe.

**TS-007 — Enforce minimum and maximum option counts before sending** (Negative; traces: FR-013; no rule)

GIVEN the menu manager is assigned to PP01 and the relevant modifier groups records are in scope,  
WHEN the user attempts to enforce minimum and maximum option counts before sending,  
THEN A required one-of-one milk group rejects both zero and two selections.

**TS-008 — Carry the charged option and its ingredient changes into preparation** (Calculation; traces: FR-015; BR-MNU-04)

GIVEN the menu manager is assigned to PP01 and the relevant options records are in scope,  
WHEN the user attempts to carry the charged option and its ingredient changes into preparation,  
THEN One extra shot adds USD 0.50 and 9 g of coffee to the selected drink.

### 23.3 Prices, deals and charges


**TS-009 — Resolve a single effective price book by channel, outlet and time** (Negative; traces: FR-019; BR-PRC-01)

GIVEN the menu manager is assigned to PP01 and the relevant price books records are in scope,  
WHEN the user attempts to resolve a single effective price book by channel, outlet and time,  
THEN An 11:00 dine-in order cannot inherit a delivery-only price.

**TS-010 — Apply one eligible offer to qualifying quantities under a declared stacking policy** (Calculation; traces: FR-021; BR-PRC-02)

GIVEN the menu manager is assigned to PP01 and the relevant offers records are in scope,  
WHEN the user attempts to apply one eligible offer to qualifying quantities under a declared stacking policy,  
THEN Two eligible drinks trigger one USD 1 basket discount.

**TS-011 — Calculate service charges using the configured discounted base** (Calculation; traces: FR-023; no rule)

GIVEN the menu manager is assigned to PP01 and the relevant charges records are in scope,  
WHEN the user attempts to calculate service charges using the configured discounted base,  
THEN An illustrative 5% service charge on USD 10 is USD 0.50.

**TS-012 — Require independent approval above the cashier's discount ceiling** (Calculation; traces: FR-025, FR-063; no rule)

GIVEN the menu manager is assigned to PP01 and the relevant overrides records are in scope,  
WHEN the user attempts to require independent approval above the cashier's discount ceiling,  
THEN A USD 2 override with a USD 1 limit stays pending until approved.

### 23.4 Tables and guest service


**TS-013 — Group tables by outlet and service area** (Positive; traces: FR-027; BR-FLR-01)

GIVEN the server is assigned to PP01 and the relevant areas records are in scope,  
WHEN the user attempts to group tables by outlet and service area,  
THEN The terrace filter shows only tables assigned to that terrace.

**TS-014 — Serialize opening a table session across serving devices** (Positive; traces: FR-029; BR-FLR-02)

GIVEN the server is assigned to PP01 and the relevant dining tables records are in scope,  
WHEN the user attempts to serialize opening a table session across serving devices,  
THEN Two simultaneous starts on table T04 create one active service session.

**TS-015 — Transfer an open party without reissuing sent food** (Negative; traces: FR-031; no rule)

GIVEN the server is assigned to PP01 and the relevant table sessions records are in scope,  
WHEN the user attempts to transfer an open party without reissuing sent food,  
THEN Moving T04 to T08 preserves its lines and creates zero new kitchen tickets.

**TS-016 — Assign individual items to guest seats for bill splitting** (Positive; traces: FR-033; no rule)

GIVEN the server is assigned to PP01 and the relevant seat allocations records are in scope,  
WHEN the user attempts to assign individual items to guest seats for bill splitting,  
THEN Moving one of two identical drinks to seat 2 leaves one drink on seat 1.

### 23.5 Order entry and fulfillment


**TS-017 — Support dine-in, takeaway and delivery with channel-specific required fields** (Positive; traces: FR-035; BR-ORD-01)

GIVEN the cashier is assigned to PP01 and the relevant orders records are in scope,  
WHEN the user attempts to support dine-in, takeaway and delivery with channel-specific required fields,  
THEN A takeaway order receives a pickup reference without requiring a dining table.

**TS-018 — Snapshot price, route and requested preparation for each order line** (Calculation; traces: FR-037; BR-ORD-02)

GIVEN the cashier is assigned to PP01 and the relevant order lines records are in scope,  
WHEN the user attempts to snapshot price, route and requested preparation for each order line,  
THEN Changing tomorrow's latte price leaves today's sent line at USD 3.00.

**TS-019 — Persist each option separately from free-text instructions** (Positive; traces: FR-039; no rule)

GIVEN the cashier is assigned to PP01 and the relevant line options records are in scope,  
WHEN the user attempts to persist each option separately from free-text instructions,  
THEN An extra shot and a no-ice note appear distinctly on the station ticket.

**TS-020 — Show completed and outstanding station items before handoff** (Positive; traces: FR-041; no rule)

GIVEN the cashier is assigned to PP01 and the relevant handoffs records are in scope,  
WHEN the user attempts to show completed and outstanding station items before handoff,  
THEN One ready drink and one cooking sandwich show a partially ready order.

### 23.6 Kitchen and barista display


**TS-021 — Route drinks and hot food to distinct assigned preparation stations** (Positive; traces: FR-045; BR-KDS-01)

GIVEN the station operator is assigned to PP01 and the relevant stations records are in scope,  
WHEN the user attempts to route drinks and hot food to distinct assigned preparation stations,  
THEN A latte reaches Bar and a sandwich reaches Kitchen with the same order number.

**TS-022 — Deduplicate ticket dispatch by order, station and send revision** (Positive; traces: FR-044, FR-047, FR-054; BR-KDS-02)

GIVEN the station operator is assigned to PP01 and the relevant tickets records are in scope,  
WHEN the user attempts to deduplicate ticket dispatch by order, station and send revision,  
THEN Repeating the same send three times leaves one logical ticket per station.

**TS-023 — Commit one preparation start and one ingredient issue per item revision** (Positive; traces: FR-049; BR-KDS-03)

GIVEN the station operator is assigned to PP01 and the relevant ticket items records are in scope,  
WHEN the user attempts to commit one preparation start and one ingredient issue per item revision,  
THEN Two devices starting the same latte deduct its ingredients once.

**TS-024 — Link a replacement to its original preparation item and reason** (Positive; traces: FR-051; no rule)

GIVEN the station operator is assigned to PP01 and the relevant remakes records are in scope,  
WHEN the user attempts to link a replacement to its original preparation item and reason,  
THEN A remake creates one replacement ticket item and no new customer charge.

### 23.7 Checks, splitting and receipts


**TS-025 — Recalculate amounts from server-side line and pricing snapshots** (Calculation; traces: FR-055, FR-063; BR-BIL-01)

GIVEN the cashier is assigned to PP01 and the relevant checks records are in scope,  
WHEN the user attempts to recalculate amounts from server-side line and pricing snapshots,  
THEN Two USD 3 lattes, one USD 0.50 extra shot and one USD 4.50 sandwich total USD 11 before discount.

**TS-026 — Allocate each ordered quantity once across active checks** (Negative; traces: FR-057; BR-BIL-02)

GIVEN the cashier is assigned to PP01 and the relevant check lines records are in scope,  
WHEN the user attempts to allocate each ordered quantity once across active checks,  
THEN A line for two drinks split one each cannot support a third allocation.

**TS-027 — Split an open check by guest, selected item or amount** (Calculation; traces: FR-059, FR-064; BR-BIL-03)

GIVEN the cashier is assigned to PP01 and the relevant splits records are in scope,  
WHEN the user attempts to split an open check by guest, selected item or amount,  
THEN Splitting USD 10 equally three ways yields USD 3.33, USD 3.33 and USD 3.34.

**TS-028 — Generate one numbered final receipt for each settled check** (Negative; traces: FR-061; no rule)

GIVEN the cashier is assigned to PP01 and the relevant receipts records are in scope,  
WHEN the user attempts to generate one numbered final receipt for each settled check,  
THEN A receipt preview cannot consume a final receipt number.

### 23.8 Payments and refunds


**TS-029 — Settle a check using a combination of verified tenders** (Calculation; traces: FR-065; BR-PAY-01)

GIVEN the finance officer is assigned to PP01 and the relevant tenders records are in scope,  
WHEN the user attempts to settle a check using a combination of verified tenders,  
THEN USD 4 cash and USD 6 verified QR settle USD 10 with no balance.

**TS-030 — Authenticate provider events and match merchant, amount and currency** (Calculation; traces: FR-067; BR-PAY-02)

GIVEN the finance officer is assigned to PP01 and the relevant payment events records are in scope,  
WHEN the user attempts to authenticate provider events and match merchant, amount and currency,  
THEN A verified USD 5 event cannot complete a USD 6 QR intent.

**TS-031 — Cap approved refunds by the remaining captured amount** (Calculation; traces: FR-069; BR-PAY-03)

GIVEN the finance officer is assigned to PP01 and the relevant refunds records are in scope,  
WHEN the user attempts to cap approved refunds by the remaining captured amount,  
THEN A USD 6 tender with a prior USD 2 refund has USD 4 available.

**TS-032 — Snapshot the authorized conversion rate with each foreign tender** (Calculation; traces: FR-071; no rule)

GIVEN the finance officer is assigned to PP01 and the relevant fx rates records are in scope,  
WHEN the user attempts to snapshot the authorized conversion rate with each foreign tender,  
THEN USD 10 at illustrative KHR 4000 per USD is KHR 40000.

### 23.9 Recipes and batch preparation


**TS-033 — Version recipes before changing their ingredient requirements** (Calculation; traces: FR-073; BR-REC-01)

GIVEN the recipe manager is assigned to PP01 and the relevant recipes records are in scope,  
WHEN the user attempts to version recipes before changing their ingredient requirements,  
THEN A sent latte using revision 1 retains its 18 g requirement after revision 2 is published.

**TS-034 — Convert each recipe component to the ingredient's base unit** (Positive; traces: FR-075; BR-REC-02)

GIVEN the recipe manager is assigned to PP01 and the relevant components records are in scope,  
WHEN the user attempts to convert each recipe component to the ingredient's base unit,  
THEN A component recorded as 0.180 L deducts 180 ml per serving.

**TS-035 — Consume source lots and create the actual prepared yield together** (Positive; traces: FR-077; no rule)

GIVEN the recipe manager is assigned to PP01 and the relevant prep batches records are in scope,  
WHEN the user attempts to consume source lots and create the actual prepared yield together,  
THEN A syrup batch yielding 900 ml creates exactly 900 ml available for use.

**TS-036 — Apply the frozen recipe and selected substitutions at preparation start** (Calculation; traces: FR-079; BR-REC-04)

GIVEN the recipe manager is assigned to PP01 and the relevant usage events records are in scope,  
WHEN the user attempts to apply the frozen recipe and selected substitutions at preparation start,  
THEN Two 18 g lattes plus one 9 g extra shot consume 45 g of beans.

### 23.10 Ingredients and outlet stock


**TS-037 — Track each ingredient in its designated base unit and purchase pack size** (Calculation; traces: FR-081; BR-INV-01)

GIVEN the stock controller is assigned to PP01 and the relevant ingredients records are in scope,  
WHEN the user attempts to track each ingredient in its designated base unit and purchase pack size,  
THEN Receiving two 1 kg coffee bags creates 2000 g of beans.

**TS-038 — Allocate eligible lots in earliest-expiry order with a stable tie-breaker** (Calculation; traces: FR-083; BR-INV-02)

GIVEN the stock controller is assigned to PP01 and the relevant lots records are in scope,  
WHEN the user attempts to allocate eligible lots in earliest-expiry order with a stable tie-breaker,  
THEN A 20 g issue uses the earlier eligible lot before a later one.

**TS-039 — Append signed movements for receipts, usage, transfer, waste and approved adjustments** (Calculation; traces: FR-085; no rule)

GIVEN the stock controller is assigned to PP01 and the relevant movements records are in scope,  
WHEN the user attempts to append signed movements for receipts, usage, transfer, waste and approved adjustments,  
THEN A 2000 g receipt less 45 g usage leaves 1955 g before other movements.

**TS-040 — Separate store, prep, quarantine and transit balances** (Positive; traces: FR-087; no rule)

GIVEN the stock controller is assigned to PP01 and the relevant locations records are in scope,  
WHEN the user attempts to separate store, prep, quarantine and transit balances,  
THEN A stockroom receipt leaves the bar bin unchanged until transfer.

### 23.11 Purchasing and branch transfers


**TS-041 — Require an approved supplier for new purchase commitments** (Positive; traces: FR-089; BR-PUR-01)

GIVEN the purchasing officer is assigned to PP01 and the relevant suppliers records are in scope,  
WHEN the user attempts to require an approved supplier for new purchase commitments,  
THEN A suspended supplier is excluded from new orders.

**TS-042 — Authorize order quantities and prices before receiving** (Negative; traces: FR-091; BR-PUR-02)

GIVEN the purchasing officer is assigned to PP01 and the relevant purchase orders records are in scope,  
WHEN the user attempts to authorize order quantities and prices before receiving,  
THEN An unapproved order cannot receive stock.

**TS-043 — Post received ingredients and cost by accepted quantity and pack conversion** (Calculation; traces: FR-093; no rule)

GIVEN the purchasing officer is assigned to PP01 and the relevant goods receipts records are in scope,  
WHEN the user attempts to post received ingredients and cost by accepted quantity and pack conversion,  
THEN Two accepted USD 12 bags of 1 kg each create 2000 g valued at USD 24.

**TS-044 — Track stock between dispatch and destination acceptance** (Calculation; traces: FR-095; no rule)

GIVEN the purchasing officer is assigned to PP01 and the relevant transfers records are in scope,  
WHEN the user attempts to track stock between dispatch and destination acceptance,  
THEN Sending 1000 g decreases the origin by 1000 g and increases transit by 1000 g.

### 23.12 Waste and stock counts


**TS-045 — Distinguish unissued stock waste from ingredients already consumed in preparation** (Positive; traces: FR-097; BR-CNT-01)

GIVEN the stock controller is assigned to PP01 and the relevant waste records are in scope,  
WHEN the user attempts to distinguish unissued stock waste from ingredients already consumed in preparation,  
THEN Logging a discarded prepared latte records loss without issuing its ingredients twice.

**TS-046 — Preserve a count snapshot and isolate movements after its cutoff** (Positive; traces: FR-099; BR-CNT-02)

GIVEN the stock controller is assigned to PP01 and the relevant counts records are in scope,  
WHEN the user attempts to preserve a count snapshot and isolate movements after its cutoff,  
THEN A transfer received after cutoff is absent from the original book balance.

**TS-047 — Calculate variance as observed less expected in the base unit** (Calculation; traces: FR-101; no rule)

GIVEN the stock controller is assigned to PP01 and the relevant count lines records are in scope,  
WHEN the user attempts to calculate variance as observed less expected in the base unit,  
THEN 1945 g counted against 1955 g expected produces a minus 10 g variance.

**TS-048 — Require independent authorization for a stock correction** (Calculation; traces: FR-103; no rule)

GIVEN the stock controller is assigned to PP01 and the relevant adjustments records are in scope,  
WHEN the user attempts to require independent authorization for a stock correction,  
THEN A requester cannot approve their own minus 10 g correction.

### 23.13 Customers and loyalty


**TS-049 — Allow anonymous sales without forcing loyalty enrollment** (Positive; traces: FR-105; BR-CRM-01)

GIVEN the outlet supervisor is assigned to PP01 and the relevant customers records are in scope,  
WHEN the user attempts to allow anonymous sales without forcing loyalty enrollment,  
THEN A guest check completes without a customer ID.

**TS-050 — Define eligible net spend and award rounding by program version** (Calculation; traces: FR-107; BR-CRM-02)

GIVEN the outlet supervisor is assigned to PP01 and the relevant loyalty rules records are in scope,  
WHEN the user attempts to define eligible net spend and award rounding by program version,  
THEN An illustrative one point per whole USD on USD 10 eligible spend earns 10 points.

**TS-051 — Record award and redemption events once per business reference** (Calculation; traces: FR-109; no rule)

GIVEN the outlet supervisor is assigned to PP01 and the relevant point events records are in scope,  
WHEN the user attempts to record award and redemption events once per business reference,  
THEN Two settlement notifications for one eligible USD 10 check yield 10 points total.

**TS-052 — Separate pickup notices from promotional opt-ins** (Positive; traces: FR-111; no rule)

GIVEN the outlet supervisor is assigned to PP01 and the relevant consents records are in scope,  
WHEN the user attempts to separate pickup notices from promotional opt-ins,  
THEN A marketing opt-out leaves an independently requested pickup notice eligible.

### 23.14 Pickup and delivery


**TS-053 — Deduplicate external orders using outlet, channel and partner reference** (Positive; traces: FR-113; BR-DLV-01)

GIVEN the server is assigned to PP01 and the relevant channel orders records are in scope,  
WHEN the user attempts to deduplicate external orders using outlet, channel and partner reference,  
THEN Two arrivals of EXT17 create one internal order.

**TS-054 — Show a pickup reference without exposing guest details** (Positive; traces: FR-115; BR-DLV-02)

GIVEN the server is assigned to PP01 and the relevant pickup queue records are in scope,  
WHEN the user attempts to show a pickup reference without exposing guest details,  
THEN The public board shows A017 and no phone number or full name.

**TS-055 — Record courier handoff separately from delivery completion** (Positive; traces: FR-117; no rule)

GIVEN the server is assigned to PP01 and the relevant dispatches records are in scope,  
WHEN the user attempts to record courier handoff separately from delivery completion,  
THEN One courier pickup changes the order to dispatched and delivery proof closes it.

**TS-056 — Record platform fees separately from gross food sales** (Calculation; traces: FR-119; BR-DLV-04)

GIVEN the server is assigned to PP01 and the relevant partner settlements records are in scope,  
WHEN the user attempts to record platform fees separately from gross food sales,  
THEN USD 20 gross less USD 3 platform fee yields USD 17 expected remittance.

### 23.15 Shift close and accounting


**TS-057 — Restrict a register and currency to one open drawer session** (Calculation; traces: FR-121; BR-FIN-01)

GIVEN the finance officer is assigned to PP01 and the relevant shifts records are in scope,  
WHEN the user attempts to restrict a register and currency to one open drawer session,  
THEN Two simultaneous shift starts for the same USD till produce one open shift.

**TS-058 — Post signed movements for cash sales, refunds, payouts and drops** (Calculation; traces: FR-123; BR-FIN-02)

GIVEN the finance officer is assigned to PP01 and the relevant cash entries records are in scope,  
WHEN the user attempts to post signed movements for cash sales, refunds, payouts and drops,  
THEN A USD 4 cash portion increases expected cash by USD 4.

**TS-059 — Calculate drawer difference using cash movements and opening float** (Calculation; traces: FR-125; BR-FIN-03)

GIVEN the finance officer is assigned to PP01 and the relevant closings records are in scope,  
WHEN the user attempts to calculate drawer difference using cash movements and opening float,  
THEN USD 50 opening plus USD 4 cash less USD 2 payout gives USD 52 expected and USD 51 counted gives minus USD 1.

**TS-060 — Balance each accounting export event within one currency** (Calculation; traces: FR-127; no rule)

GIVEN the finance officer is assigned to PP01 and the relevant journals records are in scope,  
WHEN the user attempts to balance each accounting export event within one currency,  
THEN A USD 10 sale posts USD 4 drawer cash and USD 6 clearing against USD 10 sales.

### 23.16 Reporting and audit


**TS-061 — Apply the assigned outlet and cost-visibility policy to reports** (Negative; traces: FR-129; BR-RPT-01)

GIVEN the business auditor is assigned to PP01 and the relevant report runs records are in scope,  
WHEN the user attempts to apply the assigned outlet and cost-visibility policy to reports,  
THEN A single-branch viewer cannot include another outlet's sales.

**TS-062 — Log changes to prices, recipes, comps, voids, refunds and approvals** (Positive; traces: FR-131; BR-RPT-02)

GIVEN the business auditor is assigned to PP01 and the relevant audit events records are in scope,  
WHEN the user attempts to log changes to prices, recipes, comps, voids, refunds and approvals,  
THEN One supervisor comp records initiator, approver, amount and reason.

**TS-063 — Stage menu, recipe and opening inventory data before live activation** (Positive; traces: FR-133; no rule)

GIVEN the business auditor is assigned to PP01 and the relevant imports records are in scope,  
WHEN the user attempts to stage menu, recipe and opening inventory data before live activation,  
THEN A recipe with a missing ingredient blocks its affected import batch.

**TS-064 — Queue station and receipt output durably alongside the source transaction** (Positive; traces: FR-135; no rule)

GIVEN the business auditor is assigned to PP01 and the relevant device jobs records are in scope,  
WHEN the user attempts to queue station and receipt output durably alongside the source transaction,  
THEN A printer outage leaves a recoverable job for a completed sale.

### 23.17 Cross-module acceptance


**TS-065 — Competing table starts** (Concurrency; traces: FR-029, FR-031; no rule)

GIVEN T04 is free,  
WHEN two servers open it simultaneously,  
THEN one active session is returned and the loser sees the existing party.

**TS-066 — Duplicate round submission** (Concurrency; traces: FR-035, FR-044, FR-047, FR-054; no rule)

GIVEN a mixed order has two drinks and one sandwich,  
WHEN the same send key arrives twice,  
THEN Bar receives two drinks and Kitchen one sandwich under two logical tickets.

**TS-067 — Changed milk before start** (Positive; traces: FR-039, FR-049, FR-079; no rule)

GIVEN a latte is acknowledged but unstarted,  
WHEN the guest changes dairy to oat and the bar confirms,  
THEN one 180 ml oat issue occurs and dairy usage stays zero.

**TS-068 — Changed milk after start** (Edge; traces: FR-051, FR-079, FR-097; no rule)

GIVEN a dairy latte has started,  
WHEN a replacement oat latte is approved after disposal,  
THEN the original issue stays, its loss is linked and one new preparation consumes oat drink.

**TS-069 — Duplicate issue protection** (Concurrency; traces: FR-049, FR-079; no rule)

GIVEN an extra-shot latte needs 27 g beans,  
WHEN two screens request start for the same revision,  
THEN the ledger records 27 g once.

**TS-070 — Partial readiness** (Negative; traces: FR-041, FR-044, FR-047, FR-054; no rule)

GIVEN two drinks are ready but food is pending,  
WHEN staff request final handoff,  
THEN the system identifies the pending sandwich and withholds full completion.

**TS-071 — Delayed QR result** (Edge; traces: FR-065, FR-067; no rule)

GIVEN USD 4 cash is applied to the USD 10 check,  
WHEN a delayed USD 6 success arrives after terminal recovery,  
THEN one USD 6 tender closes the check without another payment request.

**TS-072 — Duplicate platform order** (Concurrency; traces: FR-044, FR-047, FR-054, FR-113; no rule)

GIVEN two EXT17 messages arrive together,  
WHEN workers process the same partner business key,  
THEN exactly one internal order is created.

**TS-073 — Wrong outlet device** (Negative; traces: FR-003, FR-045; no rule)

GIVEN a paired display belongs to SR01,  
WHEN it requests a PP01 ticket,  
THEN the display receives no ticket contents.

**TS-074 — Rounding remainder** (Calculation; traces: FR-057, FR-059, FR-064; no rule)

GIVEN three diners split USD 10 equally,  
WHEN the cashier commits the split,  
THEN the last allocated check receives USD 3.34 and the others receive USD 3.33.

**TS-075 — After-midnight cutoff** (Edge; traces: FR-001, FR-121; no rule)

GIVEN the local cutoff is 04:00,  
WHEN sales post at 03:59:59 and 04:00:00,  
THEN the sales fall on consecutive trading dates.

**TS-076 — Price and tax** (Calculation; traces: FR-023, FR-055, FR-063; no rule)

GIVEN a USD 10 check uses illustrative 5% service and 10% exclusive tax on the service-inclusive base,  
WHEN the server computes charges,  
THEN the total is USD 11.55 with USD 0.50 service and USD 1.05 tax.

**TS-077 — Batch issue and cost** (Calculation; traces: FR-077, FR-079; no rule)

GIVEN a USD 4.50 syrup batch produces 900 ml,  
WHEN a recipe uses 20 ml,  
THEN the batch retains 880 ml and the portion costs USD 0.10.

**TS-078 — Refund without restocking** (Negative; traces: FR-069, FR-079; no rule)

GIVEN a prepared latte is refunded for service quality,  
WHEN the verified refund posts,  
THEN the cash or provider credit is recorded and the consumed beans remain issued.

**TS-079 — Free remake accounting** (Calculation; traces: FR-051, FR-079; no rule)

GIVEN a standard latte consumes 18 g of beans,  
WHEN one free replacement is also prepared,  
THEN the combined 36 g issue supports a single charged drink.

**TS-080 — Stock shortfall** (Edge; traces: FR-049, FR-083; no rule)

GIVEN only 15 g of eligible coffee remains for an 18 g recipe,  
WHEN the station requests start,  
THEN all component postings are rolled back and the shortage appears for review.

**TS-081 — Delivery remittance variance** (Calculation; traces: FR-113, FR-119; no rule)

GIVEN gross sales are USD 20 with a USD 3 fee,  
WHEN the partner sends USD 16,  
THEN one USD 1 shortage is shown.

**TS-082 — Printer retry after settlement** (Edge; traces: FR-061, FR-135; no rule)

GIVEN the printer times out after settlement,  
WHEN the cashier retries the output job,  
THEN one original receipt number exists and no extra drawer movement appears.

**TS-083 — Frozen buy price** (Positive; traces: FR-079, FR-083; no rule)

GIVEN the order consumed 45 g at USD 0.012 per gram,  
WHEN a later receipt arrives at a higher unit cost,  
THEN the original coffee cost remains USD 0.54.

**TS-084 — Independent count control** (Negative; traces: FR-099, FR-103; no rule)

GIVEN the observer counted 1945 g against 1955 g,  
WHEN the same person attempts to approve the correction,  
THEN the adjustment stays unposted until an independent decision.

**TS-085 — Point reversal** (Calculation; traces: FR-069, FR-109; no rule)

GIVEN a USD 10 eligible sale earned ten fixture points,  
WHEN USD 4 is refunded against it,  
THEN six net points remain on the sale.

**TS-086 — Closed check correction** (Negative; traces: FR-037, FR-055, FR-063; no rule)

GIVEN a check has a final receipt,  
WHEN a cashier attempts to alter its original price,  
THEN the sale stays intact and correction requires a linked approved adjustment.

| Scenario type | Count |
|---|---|
| Positive | 28 |
| Negative | 15 |
| Calculation | 34 |
| Concurrency | 4 |
| Edge | 5 |
| Total | 86 |


## 24. Project Scope and Implementation Phases


| Phase | Scope | Exit gate |
|---|---|---|
| 1 | Outlet setup, staff roles, menu, modifier rules, prices and recipes | Approved bilingual menu and reproducible ingredient and price fixtures |
| 2 | Table and takeaway service, KDS, billing, tenders, stock and shift close | Complete A017 and a split dine-in table without duplicate production or revenue |
| 3 | Procurement, waste, counts, delivery, loyalty and refunds | Reconcile partner payout, stock variance, returned tender and points |
| 4 | Reporting, migration, resilience and device pilot | Validate historical totals, printer fallback, recovery and permissions at the pilot outlet |
| 5 | Rollout and stabilization | Staff sign off a complete trading cycle per outlet and finance reconciles openings |

## 25. Risks and Mitigation


| Risk | Control and verification | Owner |
|---|---|---|
| Duplicate kitchen order | Race two sends with one original revision and inspect station jobs. | Service lead |
| Wrong drink due to amendment | Preserve original instructions and require acknowledgment for a changed prepared item. | Bar lead |
| Duplicate stock consumption | Link preparation, waste and remakes by attempt ID. Reconcile lot issues. | Inventory lead |
| Two payments for one check | Use replay keys and provider inquiry after timeouts. | Finance lead |
| Unclear pickup or missed food | Aggregate readiness for every destination and test partial handoff. | Expediter |
| Outage during peak service | Rehearse controlled manual order numbering, print fallback and recovery. | Outlet supervisor |
| Mismatched delivery revenue | Reconcile gross sales, platform fees and received amounts separately. | Finance lead |


## 26. Appendices


The appendices provide deployment, traceability, inventory and reference material. Appendices B, C, D, E and H are generated from the same requirement registry as Sections 7–23, so identifiers are consistent.

## Appendix A. Docker Compose Deployment Blueprint


Deploy ingress, web, API, worker, PostgreSQL, Redis and private object storage. The pilot runs with pinned images, secret references and durable volumes. The outlet device agent pairs with its assigned station and print destinations. Retain the approved credentials and TLS configuration outside the source archive.
```yaml
services:
  web:
    image: ${WEB_IMAGE}
    networks: [edge, app]
  api:
    image: ${API_IMAGE}
    env_file: ./secrets/api.env
    networks: [app, data]
  worker:
    image: ${WORKER_IMAGE}
    env_file: ./secrets/worker.env
    networks: [data, outbound]
  postgres:
    image: ${POSTGRES_IMAGE}
    env_file: ./secrets/postgres.env
    volumes: ["db:/var/lib/postgresql/data"]
    networks: [data]
  redis:
    image: ${REDIS_IMAGE}
    networks: [data]
  objectstore:
    image: ${MINIO_IMAGE}
    command: ["server", "/data"]
    env_file: ./secrets/storage.env
    volumes: ["media:/data"]
    networks: [data]
networks:
  edge: {}
  app: {internal: true}
  data: {internal: true}
  outbound: {}
volumes:
  db: {}
  media: {}
```

## Appendix B. Requirements Traceability Matrix


Every mandatory functional requirement is mapped to business rules, database entities, API endpoints, UI screens, acceptance criteria, acceptance test cases and Given-When-Then scenarios. Optional requirements follow the same pattern when enabled.

| Req ID | Title | Phase | Business rules | Database entities | API endpoints | UI screens | AC | Tests |
|---|---|---|---|---|---|---|---|---|
| FR-001 | Assign each outlet its own trading-day cutoff and time zone | 1 | BR-IAM-01 | outlets | API-IAM-005 | UI-IAM-01 | AC-001 | AT-001 ; TS-001, TS-075 |
| FR-002 | Protect the historical outlet identity on receipts | 1 | BR-IAM-01 | outlets | API-IAM-003 | UI-IAM-01 | AC-002 | AT-002 |
| FR-003 | Pair a register to one approved outlet | 1 | BR-IAM-02 | terminals | API-IAM-011 | UI-IAM-02 | AC-003 | AT-003 ; TS-002, TS-073 |
| FR-004 | Invalidate a retired terminal's active access | 1 | BR-IAM-02 | terminals | API-IAM-012 | UI-IAM-02 | AC-004 | AT-004 |
| FR-005 | Disable active staff sessions after account suspension | 1 | — | users | API-IAM-018 | UI-IAM-03 | AC-005 | AT-005 ; TS-003 |
| FR-006 | Require a second factor for administrative work | 1 | — | users | API-IAM-016 | UI-IAM-03 | AC-006 | AT-006 |
| FR-007 | Restrict staff duties by active outlet and role | 1 | — | grants | API-IAM-024 | UI-IAM-04 | AC-007 | AT-007 ; TS-004 |
| FR-008 | Expire temporary cover at the configured instant | 1 | — | grants | API-IAM-025 | UI-IAM-04 | AC-008 | AT-008 |
| FR-009 | Publish bilingual menu names and a preparation destination | 1 | BR-MNU-01 | menu_items | API-MNU-005 | UI-MNU-01 | AC-009 | AT-009 ; TS-005 |
| FR-010 | Keep retired dishes on historical checks | 1 | BR-MNU-01 | menu_items | API-MNU-006 | UI-MNU-01 | AC-010 | AT-010 |
| FR-011 | Resolve the price and recipe for the selected size | 1 | BR-MNU-02 | variants | API-MNU-012 | UI-MNU-02 | AC-011 | AT-011 ; TS-006 |
| FR-012 | Prevent accidental substitutions between sizes | 1 | BR-MNU-02 | variants | API-MNU-010 | UI-MNU-02 | AC-012 | AT-012 |
| FR-013 | Enforce minimum and maximum option counts before sending | 1 | — | modifier_groups | API-MNU-018 | UI-MNU-03 | AC-013 | AT-013 ; TS-007 |
| FR-014 | Preserve display order for fast counter entry | 1 | — | modifier_groups | API-MNU-016 | UI-MNU-03 | AC-014 | AT-014 |
| FR-015 | Carry the charged option and its ingredient changes into preparation | 1 | BR-MNU-04 | options | API-MNU-024 | UI-MNU-04, UI-ORD-05 | AC-015 | AT-015 ; TS-008 |
| FR-016 | Replace the default ingredient when an alternative is selected | 1 | BR-MNU-04 | options | API-MNU-022 | UI-MNU-04, UI-ORD-05 | AC-016 | AT-016 |
| FR-017 | Channel availability | 1 | — | menu_items, variants | API-MNU-003, API-MNU-010 | UI-MNU-01, UI-MNU-02 | AC-017 | AT-017 |
| FR-018 | Meal deal routing | 1 | — | menu_items, order_lines, ticket_items | API-MNU-005, API-ORD-003 | UI-MNU-01, UI-ORD-01, UI-ORD-05 | AC-018 | AT-018 ; TS-005 |
| FR-019 | Resolve a single effective price book by channel, outlet and time | 1 | BR-PRC-01 | price_books | API-PRC-005 | UI-PRC-01 | AC-019 | AT-019 ; TS-009 |
| FR-020 | Reject overlapping rules with identical priority | 1 | BR-PRC-01 | price_books | API-PRC-003 | UI-PRC-01 | AC-020 | AT-020 |
| FR-021 | Apply one eligible offer to qualifying quantities under a declared stacking policy | 1 | BR-PRC-02 | offers | API-PRC-011 | UI-PRC-02 | AC-021 | AT-021 ; TS-010 |
| FR-022 | Use a half-open promotional window | 1 | BR-PRC-02 | offers | API-PRC-012 | UI-PRC-02 | AC-022 | AT-022 |
| FR-023 | Calculate service charges using the configured discounted base | 1 | — | charges | API-PRC-018 | UI-PRC-03 | AC-023 | AT-023 ; TS-011, TS-076 |
| FR-024 | Separate inclusive tax from additional tax | 1 | — | charges | API-PRC-016 | UI-PRC-03 | AC-024 | AT-024 |
| FR-025 | Require independent approval above the cashier's discount ceiling | 1 | — | overrides | API-PRC-024 | UI-PRC-04 | AC-025 | AT-025 ; TS-012 |
| FR-026 | Retain the exact before-and-after amounts | 1 | — | overrides | API-PRC-025 | UI-PRC-04 | AC-026 | AT-026 |
| FR-027 | Group tables by outlet and service area | 2 | BR-FLR-01 | areas | API-FLR-005 | UI-FLR-01 | AC-027 | AT-027 ; TS-013 |
| FR-028 | Retire an empty area without removing table history | 2 | BR-FLR-01 | areas | API-FLR-003 | UI-FLR-01 | AC-028 | AT-028 |
| FR-029 | Serialize opening a table session across serving devices | 2 | BR-FLR-02 | dining_tables | API-FLR-011 | UI-FLR-02 | AC-029 | AT-029 ; TS-014, TS-065 |
| FR-030 | Warn before seating more guests than configured capacity | 2 | BR-FLR-02 | dining_tables | API-FLR-012 | UI-FLR-02 | AC-030 | AT-030 |
| FR-031 | Transfer an open party without reissuing sent food | 2 | — | table_sessions | API-FLR-018 | UI-FLR-03 | AC-031 | AT-031 ; TS-015, TS-065 |
| FR-032 | Combine compatible open sessions while preserving origin references | 2 | — | table_sessions | API-FLR-019 | UI-FLR-03 | AC-032 | AT-032 |
| FR-033 | Assign individual items to guest seats for bill splitting | 2 | — | seat_allocations | API-FLR-025 | UI-FLR-04 | AC-033 | AT-033 ; TS-016 |
| FR-034 | Retain unassigned shared items until explicitly allocated | 2 | — | seat_allocations | API-FLR-023 | UI-FLR-04 | AC-034 | AT-034 |
| FR-035 | Support dine-in, takeaway and delivery with channel-specific required fields | 2 | BR-ORD-01 | orders | API-ORD-005 | UI-ORD-01, UI-ORD-05 | AC-035 | AT-035 ; TS-017, TS-066 |
| FR-036 | Send only unsent changes on the next submission | 2 | BR-ORD-01 | orders | API-ORD-003 | UI-ORD-01, UI-ORD-05 | AC-036 | AT-036 |
| FR-037 | Snapshot price, route and requested preparation for each order line | 2 | BR-ORD-02 | order_lines | API-ORD-011 | UI-ORD-02, UI-ORD-05 | AC-037 | AT-037 ; TS-018, TS-086 |
| FR-038 | Preserve the original revision when editing sent food | 2 | BR-ORD-02 | order_lines | API-ORD-009 | UI-ORD-02, UI-ORD-05 | AC-038 | AT-038 |
| FR-039 | Persist each option separately from free-text instructions | 2 | — | line_options | API-ORD-017 | UI-ORD-03 | AC-039 | AT-039 ; TS-019, TS-067 |
| FR-040 | Reject options belonging to another menu item | 2 | — | line_options | API-ORD-015 | UI-ORD-03 | AC-040 | AT-040 |
| FR-041 | Show completed and outstanding station items before handoff | 2 | — | handoffs | API-ORD-023 | UI-ORD-04, UI-KDS-05 | AC-041 | AT-041 ; TS-020, TS-070 |
| FR-042 | Record the person and time responsible for release | 2 | — | handoffs | API-ORD-021 | UI-ORD-04, UI-KDS-05 | AC-042 | AT-042 |
| FR-043 | Payment and release sequence | 2 | — | orders, tenders, tickets | API-ORD-003, API-PAY-006 | UI-ORD-01, UI-ORD-05, UI-PAY-01, UI-BIL-05 | AC-043 | AT-043 |
| FR-044 | Special preparation notes | 2 | — | order_lines, tickets | API-ORD-009, API-KDS-011 | UI-ORD-02, UI-ORD-05, UI-KDS-02, UI-KDS-05 | AC-044 | AT-044 ; TS-022, TS-066, TS-070, TS-072 |
| FR-045 | Route drinks and hot food to distinct assigned preparation stations | 2 | BR-KDS-01 | stations | API-KDS-005 | UI-KDS-01 | AC-045 | AT-045 ; TS-021, TS-073 |
| FR-046 | Use an approved fallback route when the display is unavailable | 2 | BR-KDS-01 | stations | API-KDS-003 | UI-KDS-01 | AC-046 | AT-046 |
| FR-047 | Deduplicate ticket dispatch by order, station and send revision | 2 | BR-KDS-02 | tickets | API-KDS-011 | UI-KDS-02, UI-KDS-05 | AC-047 | AT-047 ; TS-022, TS-066, TS-070, TS-072 |
| FR-048 | Retain elapsed preparation time across screen refresh | 2 | BR-KDS-02 | tickets | API-KDS-013 | UI-KDS-02, UI-KDS-05 | AC-048 | AT-048 |
| FR-049 | Commit one preparation start and one ingredient issue per item revision | 2 | BR-KDS-03 | ticket_items | API-KDS-019 | UI-KDS-03, UI-KDS-05 | AC-049 | AT-049 ; TS-023, TS-067, TS-069, TS-080 |
| FR-050 | Distinguish cancellation before preparation from disposal after start | 2 | BR-KDS-03 | ticket_items | API-KDS-017 | UI-KDS-03, UI-KDS-05 | AC-050 | AT-050 |
| FR-051 | Link a replacement to its original preparation item and reason | 2 | — | remakes | API-KDS-025 | UI-KDS-04 | AC-051 | AT-051 ; TS-024, TS-068, TS-079 |
| FR-052 | Charge inventory for actual replacement consumption | 2 | — | remakes | API-KDS-023 | UI-KDS-04 | AC-052 | AT-052 |
| FR-053 | Prep delay escalation | 2 | — | tickets | API-KDS-009 | UI-KDS-02, UI-KDS-05 | AC-053 | AT-053 |
| FR-054 | Recover missed station work | 2 | — | device_jobs, tickets | API-RPT-018, API-KDS-011 | UI-RPT-04, UI-KDS-02, UI-KDS-05 | AC-054 | AT-054 ; TS-022, TS-066, TS-070, TS-072 |
| FR-055 | Recalculate amounts from server-side line and pricing snapshots | 2 | BR-BIL-01 | checks | API-BIL-005 | UI-BIL-01, UI-ORD-05 | AC-055 | AT-055 ; TS-025, TS-076, TS-086 |
| FR-056 | Block closure while any unapplied balance remains | 2 | BR-BIL-01 | checks | API-BIL-006 | UI-BIL-01, UI-ORD-05 | AC-056 | AT-056 |
| FR-057 | Allocate each ordered quantity once across active checks | 2 | BR-BIL-02 | check_lines | API-BIL-012 | UI-BIL-02, UI-BIL-05 | AC-057 | AT-057 ; TS-026, TS-074 |
| FR-058 | Distribute order discounts without losing the final minor unit | 2 | BR-BIL-02 | check_lines | API-BIL-010 | UI-BIL-02, UI-BIL-05 | AC-058 | AT-058 |
| FR-059 | Split an open check by guest, selected item or amount | 2 | BR-BIL-03 | splits | API-BIL-018 | UI-BIL-03, UI-BIL-05 | AC-059 | AT-059 ; TS-027, TS-074 |
| FR-060 | Protect paid portions from reassignment | 2 | BR-BIL-03 | splits | API-BIL-019 | UI-BIL-03, UI-BIL-05 | AC-060 | AT-060 |
| FR-061 | Generate one numbered final receipt for each settled check | 2 | — | receipts | API-BIL-025 | UI-BIL-04, UI-BIL-05 | AC-061 | AT-061 ; TS-028, TS-082 |
| FR-062 | Reprint a historical receipt without posting another tender | 2 | — | receipts | API-BIL-026 | UI-BIL-04, UI-BIL-05 | AC-062 | AT-062 |
| FR-063 | Complimentary item | 2 | — | overrides, checks, usage_events | API-PRC-024, API-BIL-005 | UI-PRC-04, UI-BIL-01, UI-ORD-05 | AC-063 | AT-063 ; TS-012, TS-025, TS-076, TS-086 |
| FR-064 | Close split parents | 2 | — | checks, splits, table_sessions | API-BIL-018, API-BIL-006 | UI-BIL-03, UI-BIL-05, UI-BIL-01, UI-ORD-05 | AC-064 | AT-064 ; TS-027, TS-074 |
| FR-065 | Settle a check using a combination of verified tenders | 2 | BR-PAY-01 | tenders | API-PAY-005 | UI-PAY-01, UI-BIL-05 | AC-065 | AT-065 ; TS-029, TS-071 |
| FR-066 | Separate cash received from cash applied | 2 | BR-PAY-01 | tenders | API-PAY-006 | UI-PAY-01, UI-BIL-05 | AC-066 | AT-066 |
| FR-067 | Authenticate provider events and match merchant, amount and currency | 2 | BR-PAY-02 | payment_events | API-PAY-011 | UI-PAY-02 | AC-067 | AT-067 ; TS-030, TS-071 |
| FR-068 | Record a successful callback only once | 2 | BR-PAY-02 | payment_events | API-PAY-010 | UI-PAY-02 | AC-068 | AT-068 |
| FR-069 | Cap approved refunds by the remaining captured amount | 2 | BR-PAY-03 | refunds | API-PAY-016 | UI-PAY-03 | AC-069 | AT-069 ; TS-031, TS-078, TS-085 |
| FR-070 | Keep financial refunds independent of ingredient returns | 2 | BR-PAY-03 | refunds | API-PAY-017 | UI-PAY-03 | AC-070 | AT-070 |
| FR-071 | Snapshot the authorized conversion rate with each foreign tender | 2 | — | fx_rates | API-PAY-024 | UI-PAY-04 | AC-071 | AT-071 ; TS-032 |
| FR-072 | Preserve transaction rate after subsequent currency changes | 2 | — | fx_rates | API-PAY-022 | UI-PAY-04 | AC-072 | AT-072 |
| FR-073 | Version recipes before changing their ingredient requirements | 1 | BR-REC-01 | recipes | API-REC-005 | UI-REC-01 | AC-073 | AT-073 ; TS-033 |
| FR-074 | Prevent two effective recipes for the same variant and preparation time | 1 | BR-REC-01 | recipes | API-REC-006 | UI-REC-01 | AC-074 | AT-074 |
| FR-075 | Convert each recipe component to the ingredient's base unit | 1 | BR-REC-02 | components | API-REC-012 | UI-REC-02 | AC-075 | AT-075 ; TS-034 |
| FR-076 | Reject an incompatible unit without an approved conversion | 1 | BR-REC-02 | components | API-REC-010 | UI-REC-02 | AC-076 | AT-076 |
| FR-077 | Consume source lots and create the actual prepared yield together | 1 | — | prep_batches | API-REC-018 | UI-REC-03 | AC-077 | AT-077 ; TS-035, TS-077 |
| FR-078 | Use actual yield to calculate the prepared unit cost | 1 | — | prep_batches | API-REC-019 | UI-REC-03 | AC-078 | AT-078 |
| FR-079 | Apply the frozen recipe and selected substitutions at preparation start | 1 | BR-REC-04 | usage_events | API-REC-023 | UI-REC-04 | AC-079 | AT-079 ; TS-036, TS-067, TS-068, TS-069, TS-077, TS-078, TS-079, TS-083 |
| FR-080 | Reverse only an authorized unconsumed issue | 1 | BR-REC-04 | usage_events | API-REC-024 | UI-REC-04 | AC-080 | AT-080 |
| FR-081 | Track each ingredient in its designated base unit and purchase pack size | 2 | BR-INV-01 | ingredients | API-INV-005 | UI-INV-01, UI-INV-05 | AC-081 | AT-081 ; TS-037 |
| FR-082 | Flag available stock at or below its configured reorder point | 2 | BR-INV-01 | ingredients | API-INV-003 | UI-INV-01, UI-INV-05 | AC-082 | AT-082 |
| FR-083 | Allocate eligible lots in earliest-expiry order with a stable tie-breaker | 2 | BR-INV-02 | lots | API-INV-011 | UI-INV-02, UI-INV-05 | AC-083 | AT-083 ; TS-038, TS-080, TS-083 |
| FR-084 | Exclude quarantined or expired lots from allocation | 2 | BR-INV-02 | lots | API-INV-012 | UI-INV-02, UI-INV-05 | AC-084 | AT-084 |
| FR-085 | Append signed movements for receipts, usage, transfer, waste and approved adjustments | 2 | — | movements | API-INV-016 | UI-INV-03 | AC-085 | AT-085 ; TS-039 |
| FR-086 | Preserve original movements when correcting an error | 2 | — | movements | API-INV-015 | UI-INV-03 | AC-086 | AT-086 |
| FR-087 | Separate store, prep, quarantine and transit balances | 2 | — | locations | API-INV-021 | UI-INV-04 | AC-087 | AT-087 ; TS-040 |
| FR-088 | Prevent retirement while any ingredient balance remains | 2 | — | locations | API-INV-019 | UI-INV-04 | AC-088 | AT-088 |
| FR-089 | Require an approved supplier for new purchase commitments | 3 | BR-PUR-01 | suppliers | API-PUR-005 | UI-PUR-01 | AC-089 | AT-089 ; TS-041 |
| FR-090 | Retain historic delivery references after suspension | 3 | BR-PUR-01 | suppliers | API-PUR-006 | UI-PUR-01 | AC-090 | AT-090 |
| FR-091 | Authorize order quantities and prices before receiving | 3 | BR-PUR-02 | purchase_orders | API-PUR-012 | UI-PUR-02, UI-INV-05 | AC-091 | AT-091 ; TS-042 |
| FR-092 | Track outstanding quantities after partial receipt | 3 | BR-PUR-02 | purchase_orders | API-PUR-013 | UI-PUR-02, UI-INV-05 | AC-092 | AT-092 |
| FR-093 | Post received ingredients and cost by accepted quantity and pack conversion | 3 | — | goods_receipts | API-PUR-020 | UI-PUR-03 | AC-093 | AT-093 ; TS-043 |
| FR-094 | Deduplicate supplier delivery references within a merchant | 3 | — | goods_receipts | API-PUR-021 | UI-PUR-03 | AC-094 | AT-094 |
| FR-095 | Track stock between dispatch and destination acceptance | 3 | — | transfers | API-PUR-027 | UI-PUR-04 | AC-095 | AT-095 ; TS-044 |
| FR-096 | Keep unresolved differences visible at the destination | 3 | — | transfers | API-PUR-028 | UI-PUR-04 | AC-096 | AT-096 |
| FR-097 | Distinguish unissued stock waste from ingredients already consumed in preparation | 3 | BR-CNT-01 | waste | API-CNT-004 | UI-CNT-01 | AC-097 | AT-097 ; TS-045, TS-068 |
| FR-098 | Require a reason and unit for spoilage | 3 | BR-CNT-01 | waste | API-CNT-003 | UI-CNT-01 | AC-098 | AT-098 |
| FR-099 | Preserve a count snapshot and isolate movements after its cutoff | 3 | BR-CNT-02 | counts | API-CNT-010 | UI-CNT-02 | AC-099 | AT-099 ; TS-046, TS-084 |
| FR-100 | Hide expected quantities from blind counters | 3 | BR-CNT-02 | counts | API-CNT-011 | UI-CNT-02 | AC-100 | AT-100 |
| FR-101 | Calculate variance as observed less expected in the base unit | 3 | — | count_lines | API-CNT-016 | UI-CNT-03 | AC-101 | AT-101 ; TS-047 |
| FR-102 | Track a second observation separately from the original | 3 | — | count_lines | API-CNT-015 | UI-CNT-03 | AC-102 | AT-102 |
| FR-103 | Require independent authorization for a stock correction | 3 | — | adjustments | API-CNT-022 | UI-CNT-04 | AC-103 | AT-103 ; TS-048, TS-084 |
| FR-104 | Post one adjustment against an approved variance | 3 | — | adjustments | API-CNT-023 | UI-CNT-04 | AC-104 | AT-104 |
| FR-105 | Allow anonymous sales without forcing loyalty enrollment | 3 | BR-CRM-01 | customers | API-CRM-004 | UI-CRM-01 | AC-105 | AT-105 ; TS-049 |
| FR-106 | Review possible duplicates before merging customer profiles | 3 | BR-CRM-01 | customers | API-CRM-003 | UI-CRM-01 | AC-106 | AT-106 |
| FR-107 | Define eligible net spend and award rounding by program version | 3 | BR-CRM-02 | loyalty_rules | API-CRM-010 | UI-CRM-02 | AC-107 | AT-107 ; TS-050 |
| FR-108 | Exclude service charge and tax when the program specifies net food value | 3 | BR-CRM-02 | loyalty_rules | API-CRM-008 | UI-CRM-02 | AC-108 | AT-108 |
| FR-109 | Record award and redemption events once per business reference | 3 | — | point_events | API-CRM-014 | UI-CRM-03 | AC-109 | AT-109 ; TS-051, TS-085 |
| FR-110 | Reverse the appropriate points after a partial refund | 3 | — | point_events | API-CRM-015 | UI-CRM-03 | AC-110 | AT-110 |
| FR-111 | Separate pickup notices from promotional opt-ins | 3 | — | consents | API-CRM-021 | UI-CRM-04 | AC-111 | AT-111 ; TS-052 |
| FR-112 | Verify current permission at dispatch | 3 | — | consents | API-CRM-019 | UI-CRM-04 | AC-112 | AT-112 |
| FR-113 | Deduplicate external orders using outlet, channel and partner reference | 3 | BR-DLV-01 | channel_orders | API-DLV-005 | UI-DLV-01 | AC-113 | AT-113 ; TS-053, TS-072, TS-081 |
| FR-114 | Confirm availability and totals before accepting partner fulfillment | 3 | BR-DLV-01 | channel_orders | API-DLV-006 | UI-DLV-01 | AC-114 | AT-114 |
| FR-115 | Show a pickup reference without exposing guest details | 3 | BR-DLV-02 | pickup_queue | API-DLV-012 | UI-DLV-02 | AC-115 | AT-115 ; TS-054 |
| FR-116 | Remove collected orders promptly from the ready list | 3 | BR-DLV-02 | pickup_queue | API-DLV-013 | UI-DLV-02 | AC-116 | AT-116 |
| FR-117 | Record courier handoff separately from delivery completion | 3 | — | dispatches | API-DLV-019 | UI-DLV-03 | AC-117 | AT-117 ; TS-055 |
| FR-118 | Limit address visibility to authorized delivery staff | 3 | — | dispatches | API-DLV-020 | UI-DLV-03 | AC-118 | AT-118 |
| FR-119 | Record platform fees separately from gross food sales | 3 | BR-DLV-04 | partner_settlements | API-DLV-026 | UI-DLV-04 | AC-119 | AT-119 ; TS-056, TS-081 |
| FR-120 | Flag missing or short provider settlement | 3 | BR-DLV-04 | partner_settlements | API-DLV-024 | UI-DLV-04 | AC-120 | AT-120 |
| FR-121 | Restrict a register and currency to one open drawer session | 2 | BR-FIN-01 | shifts | API-FIN-004 | UI-FIN-01, UI-FIN-05 | AC-121 | AT-121 ; TS-057, TS-075 |
| FR-122 | Preserve outlet trading date across a midnight shift | 2 | BR-FIN-01 | shifts | API-FIN-003 | UI-FIN-01, UI-FIN-05 | AC-122 | AT-122 |
| FR-123 | Post signed movements for cash sales, refunds, payouts and drops | 2 | BR-FIN-02 | cash_entries | API-FIN-009 | UI-FIN-02, UI-FIN-05 | AC-123 | AT-123 ; TS-058 |
| FR-124 | Exclude verified QR tenders from physical drawer amounts | 2 | BR-FIN-02 | cash_entries | API-FIN-008 | UI-FIN-02, UI-FIN-05 | AC-124 | AT-124 |
| FR-125 | Calculate drawer difference using cash movements and opening float | 2 | BR-FIN-03 | closings | API-FIN-014 | UI-FIN-03, UI-FIN-05 | AC-125 | AT-125 ; TS-059 |
| FR-126 | Keep unexplained differences open for review | 2 | BR-FIN-03 | closings | API-FIN-012 | UI-FIN-03, UI-FIN-05 | AC-126 | AT-126 |
| FR-127 | Balance each accounting export event within one currency | 2 | — | journals | API-FIN-018 | UI-FIN-04 | AC-127 | AT-127 ; TS-060 |
| FR-128 | Preserve event identifiers on repeated exports | 2 | — | journals | API-FIN-017 | UI-FIN-04 | AC-128 | AT-128 |
| FR-129 | Apply the assigned outlet and cost-visibility policy to reports | 4 | BR-RPT-01 | report_runs | API-RPT-003 | UI-RPT-01 | AC-129 | AT-129 ; TS-061 |
| FR-130 | Retain filter and cutoff evidence for a saved report | 4 | BR-RPT-01 | report_runs | API-RPT-002 | UI-RPT-01 | AC-130 | AT-130 |
| FR-131 | Log changes to prices, recipes, comps, voids, refunds and approvals | 4 | BR-RPT-02 | audit_events | API-RPT-007 | UI-RPT-02 | AC-131 | AT-131 ; TS-062 |
| FR-132 | Avoid storing payment credentials in audit detail | 4 | BR-RPT-02 | audit_events | API-RPT-006 | UI-RPT-02 | AC-132 | AT-132 |
| FR-133 | Stage menu, recipe and opening inventory data before live activation | 4 | — | imports | API-RPT-012 | UI-RPT-03 | AC-133 | AT-133 ; TS-063 |
| FR-134 | Preserve stable source keys on replay | 4 | — | imports | API-RPT-013 | UI-RPT-03 | AC-134 | AT-134 |
| FR-135 | Queue station and receipt output durably alongside the source transaction | 4 | — | device_jobs | API-RPT-017 | UI-RPT-04 | AC-135 | AT-135 ; TS-064, TS-082 |
| FR-136 | Retry output without repeating a business event | 4 | — | device_jobs | API-RPT-018 | UI-RPT-04 | AC-136 | AT-136 |


## Appendix C. Database Data Dictionary Catalogue


The complete column-level data dictionary is Section 10.2 (64 tables). This catalogue indexes every table with its module, kind, column count and the number of the subsection that defines it.

| Table | Module | Kind | Specific columns | Defined in | Description |
|---|---|---|---|---|---|
| outlets | M01 Outlet administration | master | 5 | 10.2.1 | Outlets for outlet administration. |
| terminals | M01 Outlet administration | master | 4 | 10.2.2 | Terminals for outlet administration. |
| users | M01 Outlet administration | master | 3 | 10.2.3 | Users for outlet administration. |
| grants | M01 Outlet administration | master | 5 | 10.2.4 | Grants for outlet administration. |
| menu_items | M02 Menu and modifiers | master | 8 | 10.2.5 | Menu items for menu and modifiers. |
| variants | M02 Menu and modifiers | master | 6 | 10.2.6 | Variants for menu and modifiers. |
| modifier_groups | M02 Menu and modifiers | master | 5 | 10.2.7 | Modifier groups for menu and modifiers. |
| options | M02 Menu and modifiers | master | 5 | 10.2.8 | Options for menu and modifiers. |
| price_books | M03 Prices, deals and charges | master | 7 | 10.2.9 | Price books for prices, deals and charges. |
| offers | M03 Prices, deals and charges | master | 6 | 10.2.10 | Offers for prices, deals and charges. |
| charges | M03 Prices, deals and charges | master | 5 | 10.2.11 | Charges for prices, deals and charges. |
| overrides | M03 Prices, deals and charges | master | 5 | 10.2.12 | Overrides for prices, deals and charges. |
| areas | M04 Tables and guest service | master | 3 | 10.2.13 | Areas for tables and guest service. |
| dining_tables | M04 Tables and guest service | master | 4 | 10.2.14 | Dining tables for tables and guest service. |
| table_sessions | M04 Tables and guest service | doc | 5 | 10.2.15 | Table sessions for tables and guest service. |
| seat_allocations | M04 Tables and guest service | master | 4 | 10.2.16 | Seat allocations for tables and guest service. |
| orders | M05 Order entry and fulfillment | doc | 9 | 10.2.17 | Orders for order entry and fulfillment. |
| order_lines | M05 Order entry and fulfillment | master | 10 | 10.2.18 | Order lines for order entry and fulfillment. |
| line_options | M05 Order entry and fulfillment | master | 5 | 10.2.19 | Line options for order entry and fulfillment. |
| handoffs | M05 Order entry and fulfillment | master | 6 | 10.2.20 | Handoffs for order entry and fulfillment. |
| stations | M06 Kitchen and barista display | master | 4 | 10.2.21 | Stations for kitchen and barista display. |
| tickets | M06 Kitchen and barista display | doc | 7 | 10.2.22 | Tickets for kitchen and barista display. |
| ticket_items | M06 Kitchen and barista display | master | 8 | 10.2.23 | Ticket items for kitchen and barista display. |
| remakes | M06 Kitchen and barista display | master | 5 | 10.2.24 | Remakes for kitchen and barista display. |
| checks | M07 Checks, splitting and receipts | doc | 9 | 10.2.25 | Checks for checks, splitting and receipts. |
| check_lines | M07 Checks, splitting and receipts | master | 5 | 10.2.26 | Check lines for checks, splitting and receipts. |
| splits | M07 Checks, splitting and receipts | master | 4 | 10.2.27 | Splits for checks, splitting and receipts. |
| receipts | M07 Checks, splitting and receipts | master | 6 | 10.2.28 | Receipts for checks, splitting and receipts. |
| tenders | M08 Payments and refunds | doc | 10 | 10.2.29 | Tenders for payments and refunds. |
| payment_events | M08 Payments and refunds | ledger | 8 | 10.2.30 | Payment events for payments and refunds. |
| refunds | M08 Payments and refunds | doc | 8 | 10.2.31 | Refunds for payments and refunds. |
| fx_rates | M08 Payments and refunds | master | 4 | 10.2.32 | Fx rates for payments and refunds. |
| recipes | M09 Recipes and batch preparation | master | 5 | 10.2.33 | Recipes for recipes and batch preparation. |
| components | M09 Recipes and batch preparation | master | 5 | 10.2.34 | Components for recipes and batch preparation. |
| prep_batches | M09 Recipes and batch preparation | doc | 5 | 10.2.35 | Prep batches for recipes and batch preparation. |
| usage_events | M09 Recipes and batch preparation | ledger | 8 | 10.2.36 | Usage events for recipes and batch preparation. |
| ingredients | M10 Ingredients and outlet stock | master | 6 | 10.2.37 | Ingredients for ingredients and outlet stock. |
| lots | M10 Ingredients and outlet stock | master | 8 | 10.2.38 | Lots for ingredients and outlet stock. |
| movements | M10 Ingredients and outlet stock | ledger | 6 | 10.2.39 | Movements for ingredients and outlet stock. |
| locations | M10 Ingredients and outlet stock | master | 3 | 10.2.40 | Locations for ingredients and outlet stock. |
| suppliers | M11 Purchasing and branch transfers | master | 4 | 10.2.41 | Suppliers for purchasing and branch transfers. |
| purchase_orders | M11 Purchasing and branch transfers | doc | 5 | 10.2.42 | Purchase orders for purchasing and branch transfers. |
| goods_receipts | M11 Purchasing and branch transfers | doc | 4 | 10.2.43 | Goods receipts for purchasing and branch transfers. |
| transfers | M11 Purchasing and branch transfers | doc | 6 | 10.2.44 | Transfers for purchasing and branch transfers. |
| waste | M12 Waste and stock counts | master | 5 | 10.2.45 | Waste for waste and stock counts. |
| counts | M12 Waste and stock counts | doc | 4 | 10.2.46 | Counts for waste and stock counts. |
| count_lines | M12 Waste and stock counts | master | 6 | 10.2.47 | Count lines for waste and stock counts. |
| adjustments | M12 Waste and stock counts | doc | 6 | 10.2.48 | Adjustments for waste and stock counts. |
| customers | M13 Customers and loyalty | master | 5 | 10.2.49 | Customers for customers and loyalty. |
| loyalty_rules | M13 Customers and loyalty | master | 4 | 10.2.50 | Loyalty rules for customers and loyalty. |
| point_events | M13 Customers and loyalty | ledger | 6 | 10.2.51 | Point events for customers and loyalty. |
| consents | M13 Customers and loyalty | master | 6 | 10.2.52 | Consents for customers and loyalty. |
| channel_orders | M14 Pickup and delivery | master | 4 | 10.2.53 | Channel orders for pickup and delivery. |
| pickup_queue | M14 Pickup and delivery | master | 4 | 10.2.54 | Pickup queue for pickup and delivery. |
| dispatches | M14 Pickup and delivery | doc | 5 | 10.2.55 | Dispatches for pickup and delivery. |
| partner_settlements | M14 Pickup and delivery | master | 6 | 10.2.56 | Partner settlements for pickup and delivery. |
| shifts | M15 Shift close and accounting | doc | 6 | 10.2.57 | Shifts for shift close and accounting. |
| cash_entries | M15 Shift close and accounting | ledger | 5 | 10.2.58 | Cash entries for shift close and accounting. |
| closings | M15 Shift close and accounting | master | 5 | 10.2.59 | Closings for shift close and accounting. |
| journals | M15 Shift close and accounting | ledger | 6 | 10.2.60 | Journals for shift close and accounting. |
| report_runs | M16 Reporting and audit | master | 4 | 10.2.61 | Report runs for reporting and audit. |
| audit_events | M16 Reporting and audit | ledger | 5 | 10.2.62 | Audit events for reporting and audit. |
| imports | M16 Reporting and audit | doc | 4 | 10.2.63 | Imports for reporting and audit. |
| device_jobs | M16 Reporting and audit | master | 8 | 10.2.64 | Device jobs for reporting and audit. |


## Appendix D. API Endpoint Inventory


The API exposes 395 endpoints across 65 resources. The table summarizes endpoints per module; full specifications are in Section 15.

| Module | Resources | Endpoints | ID range | Idempotent endpoints |
|---|---|---|---|---|
| M01 Outlet administration | outlets, terminals, users, grants, auth | 30 | API-IAM-001 – API-IAM-030 | 0 |
| M02 Menu and modifiers | menu_items, variants, modifier_groups, options | 25 | API-MNU-001 – API-MNU-025 | 0 |
| M03 Prices, deals and charges | price_books, offers, charges, overrides | 26 | API-PRC-001 – API-PRC-026 | 1 |
| M04 Tables and guest service | areas, dining_tables, table_sessions, seat_allocations | 26 | API-FLR-001 – API-FLR-026 | 1 |
| M05 Order entry and fulfillment | orders, order_lines, line_options, handoffs | 24 | API-ORD-001 – API-ORD-024 | 3 |
| M06 Kitchen and barista display | stations, tickets, ticket_items, remakes | 26 | API-KDS-001 – API-KDS-026 | 3 |
| M07 Checks, splitting and receipts | checks, check_lines, splits, receipts | 27 | API-BIL-001 – API-BIL-027 | 4 |
| M08 Payments and refunds | tenders, payment_events, refunds, fx_rates | 25 | API-PAY-001 – API-PAY-025 | 5 |
| M09 Recipes and batch preparation | recipes, components, prep_batches, usage_events | 24 | API-REC-001 – API-REC-024 | 4 |
| M10 Ingredients and outlet stock | ingredients, lots, movements, locations | 22 | API-INV-001 – API-INV-022 | 2 |
| M11 Purchasing and branch transfers | suppliers, purchase_orders, goods_receipts, transfers | 30 | API-PUR-001 – API-PUR-030 | 8 |
| M12 Waste and stock counts | waste, counts, count_lines, adjustments | 24 | API-CNT-001 – API-CNT-024 | 6 |
| M13 Customers and loyalty | customers, loyalty_rules, point_events, consents | 22 | API-CRM-001 – API-CRM-022 | 4 |
| M14 Pickup and delivery | channel_orders, pickup_queue, dispatches, partner_settlements | 27 | API-DLV-001 – API-DLV-027 | 3 |
| M15 Shift close and accounting | shifts, cash_entries, closings, journals | 18 | API-FIN-001 – API-FIN-018 | 4 |
| M16 Reporting and audit | report_runs, audit_events, imports, device_jobs | 19 | API-RPT-001 – API-RPT-019 | 3 |


## Appendix E. UI Screen Inventory and Navigation Map


The sidebar hierarchy, screen inventory and routes are specified in Sections 14.1 and 14.3. The table below groups screens by top-level navigation entry.

| Navigation group | Screens |
|---|---|
| Outlet administration > Outlets | Outlet administration > Outlets (UI-IAM-01) |
| Outlet administration > Terminals | Outlet administration > Terminals (UI-IAM-02) |
| Outlet administration > Users | Outlet administration > Users (UI-IAM-03) |
| Outlet administration > Grants | Outlet administration > Grants (UI-IAM-04) |
| Menu and modifiers > Menu items | Menu and modifiers > Menu items (UI-MNU-01) |
| Menu and modifiers > Variants | Menu and modifiers > Variants (UI-MNU-02) |
| Menu and modifiers > Modifier groups | Menu and modifiers > Modifier groups (UI-MNU-03) |
| Menu and modifiers > Options | Menu and modifiers > Options (UI-MNU-04) |
| Prices, deals and charges > Price books | Prices, deals and charges > Price books (UI-PRC-01) |
| Prices, deals and charges > Offers | Prices, deals and charges > Offers (UI-PRC-02) |
| Prices, deals and charges > Charges | Prices, deals and charges > Charges (UI-PRC-03) |
| Prices, deals and charges > Overrides | Prices, deals and charges > Overrides (UI-PRC-04) |
| Tables and guest service > Areas | Tables and guest service > Areas (UI-FLR-01) |
| Tables and guest service > Dining tables | Tables and guest service > Dining tables (UI-FLR-02) |
| Tables and guest service > Table sessions | Tables and guest service > Table sessions (UI-FLR-03) |
| Tables and guest service > Seat allocations | Tables and guest service > Seat allocations (UI-FLR-04) |
| Order entry and fulfillment > Orders | Order entry and fulfillment > Orders (UI-ORD-01) |
| Order entry and fulfillment > Order lines | Order entry and fulfillment > Order lines (UI-ORD-02) |
| Order entry and fulfillment > Line options | Order entry and fulfillment > Line options (UI-ORD-03) |
| Order entry and fulfillment > Handoffs | Order entry and fulfillment > Handoffs (UI-ORD-04) |
| Kitchen and barista display > Stations | Kitchen and barista display > Stations (UI-KDS-01) |
| Kitchen and barista display > Tickets | Kitchen and barista display > Tickets (UI-KDS-02) |
| Kitchen and barista display > Ticket items | Kitchen and barista display > Ticket items (UI-KDS-03) |
| Kitchen and barista display > Remakes | Kitchen and barista display > Remakes (UI-KDS-04) |
| Checks, splitting and receipts > Checks | Checks, splitting and receipts > Checks (UI-BIL-01) |
| Checks, splitting and receipts > Check lines | Checks, splitting and receipts > Check lines (UI-BIL-02) |
| Checks, splitting and receipts > Splits | Checks, splitting and receipts > Splits (UI-BIL-03) |
| Checks, splitting and receipts > Receipts | Checks, splitting and receipts > Receipts (UI-BIL-04) |
| Payments and refunds > Tenders | Payments and refunds > Tenders (UI-PAY-01) |
| Payments and refunds > Payment events | Payments and refunds > Payment events (UI-PAY-02) |
| Payments and refunds > Refunds | Payments and refunds > Refunds (UI-PAY-03) |
| Payments and refunds > Fx rates | Payments and refunds > Fx rates (UI-PAY-04) |
| Recipes and batch preparation > Recipes | Recipes and batch preparation > Recipes (UI-REC-01) |
| Recipes and batch preparation > Components | Recipes and batch preparation > Components (UI-REC-02) |
| Recipes and batch preparation > Prep batches | Recipes and batch preparation > Prep batches (UI-REC-03) |
| Recipes and batch preparation > Usage events | Recipes and batch preparation > Usage events (UI-REC-04) |
| Ingredients and outlet stock > Ingredients | Ingredients and outlet stock > Ingredients (UI-INV-01) |
| Ingredients and outlet stock > Lots | Ingredients and outlet stock > Lots (UI-INV-02) |
| Ingredients and outlet stock > Movements | Ingredients and outlet stock > Movements (UI-INV-03) |
| Ingredients and outlet stock > Locations | Ingredients and outlet stock > Locations (UI-INV-04) |
| Purchasing and branch transfers > Suppliers | Purchasing and branch transfers > Suppliers (UI-PUR-01) |
| Purchasing and branch transfers > Purchase orders | Purchasing and branch transfers > Purchase orders (UI-PUR-02) |
| Purchasing and branch transfers > Goods receipts | Purchasing and branch transfers > Goods receipts (UI-PUR-03) |
| Purchasing and branch transfers > Transfers | Purchasing and branch transfers > Transfers (UI-PUR-04) |
| Waste and stock counts > Waste | Waste and stock counts > Waste (UI-CNT-01) |
| Waste and stock counts > Counts | Waste and stock counts > Counts (UI-CNT-02) |
| Waste and stock counts > Count lines | Waste and stock counts > Count lines (UI-CNT-03) |
| Waste and stock counts > Adjustments | Waste and stock counts > Adjustments (UI-CNT-04) |
| Customers and loyalty > Customers | Customers and loyalty > Customers (UI-CRM-01) |
| Customers and loyalty > Loyalty rules | Customers and loyalty > Loyalty rules (UI-CRM-02) |
| Customers and loyalty > Point events | Customers and loyalty > Point events (UI-CRM-03) |
| Customers and loyalty > Consents | Customers and loyalty > Consents (UI-CRM-04) |
| Pickup and delivery > Channel orders | Pickup and delivery > Channel orders (UI-DLV-01) |
| Pickup and delivery > Pickup queue | Pickup and delivery > Pickup queue (UI-DLV-02) |
| Pickup and delivery > Dispatches | Pickup and delivery > Dispatches (UI-DLV-03) |
| Pickup and delivery > Partner settlements | Pickup and delivery > Partner settlements (UI-DLV-04) |
| Shift close and accounting > Shifts | Shift close and accounting > Shifts (UI-FIN-01) |
| Shift close and accounting > Cash entries | Shift close and accounting > Cash entries (UI-FIN-02) |
| Shift close and accounting > Closings | Shift close and accounting > Closings (UI-FIN-03) |
| Shift close and accounting > Journals | Shift close and accounting > Journals (UI-FIN-04) |
| Reporting and audit > Report runs | Reporting and audit > Report runs (UI-RPT-01) |
| Reporting and audit > Audit events | Reporting and audit > Audit events (UI-RPT-02) |
| Reporting and audit > Imports | Reporting and audit > Imports (UI-RPT-03) |
| Reporting and audit > Device jobs | Reporting and audit > Device jobs (UI-RPT-04) |
| Login | Login (UI-AUT-01) |
| Order entry and fulfillment > Quick sale | Order entry and fulfillment > Quick sale (UI-ORD-05) |
| Kitchen and barista display > Expediter view | Kitchen and barista display > Expediter view (UI-KDS-05) |
| Checks, splitting and receipts > Split and settle | Checks, splitting and receipts > Split and settle (UI-BIL-05) |
| Shift close and accounting > Close register | Shift close and accounting > Close register (UI-FIN-05) |
| Ingredients and outlet stock > Replenishment | Ingredients and outlet stock > Replenishment (UI-INV-05) |


## Appendix F. Accounting Export and Control Accounts


Each example is a proposed mapping for a specific business event. Finance approves recognition timing and account codes.

**Proposed export accounts**

| Code | Account | Type | Normal balance | Group |
|---|---|---|---|---|
| 101 | Cash | Asset | DR | No |
| 102 | QR clearing | Asset | DR | No |
| 103 | Partner receivable | Asset | DR | No |
| 130 | Inventory | Asset | DR | No |
| 201 | Supplier payable | Liability | CR | No |
| 400 | Menu sales | Income | CR | No |
| 501 | Food and beverage cost | Expense | DR | No |
| 502 | Platform fee | Expense | DR | No |
| 503 | Waste | Expense | DR | No |


| Example | Transaction | Trigger and transaction boundary | Debit | Credit | Balanced | Notes |
|---|---|---|---|---|---|---|
| EX-01 | Coffee receipt | Two accepted bags | 130 Inventory 24.00 | 201 Supplier payable 24.00 | Yes | 2000 g at USD 0.012 per gram. |
| EX-02 | Guest sale | A017 settled | 101 Cash 4.00; 102 QR clearing 6.00 | 400 Menu sales 10.00 | Yes | Zero-tax example after USD 1 promotion. |
| EX-03 | Coffee issue | Preparation starts | 501 Food and beverage cost 0.54 | 130 Inventory 0.54 | Yes | Coffee portion of 45 g only. Other components post independently. |
| EX-04 | Refund | USD 4 cash refund confirmed | 400 Menu sales 4.00 | 101 Cash 4.00 | Yes | A prepared item retains its original usage. |
| EX-05 | Partner order | Recognize sale and platform fee | 103 Partner receivable 17.00; 502 Platform fee 3.00 | 400 Menu sales 20.00 | Yes | Net receivable is USD 17. |
| EX-06 | Unissued stock loss | 10 g at USD 0.012 | 503 Waste 0.12 | 130 Inventory 0.12 | Yes | Separate count example after independent approval. |


Export each source event once per currency and retain its event ID on replay. Use a linked reversal to correct posted errors.

## Appendix G. Document Numbering Conventions


Use internal UUIDs, a guest-friendly pickup reference unique within the outlet trading day, and a separate receipt series. Example PP01-RCP-2026-000017 identifies a receipt. A017 identifies a pickup. A station slip adds destination and send revision. An amended slip carries the original reference and a visible change marker. Do not reuse an issued receipt number after void or refund.

## Appendix H. Business Document Status Transitions


Allowed transitions for every document table. Any other transition returns 409 INVALID_STATE. The `status` CHECK constraint of each table lists exactly these states.

| Document table | Module | Allowed transitions |
|---|---|---|
| table_sessions | M04 Tables and guest service | open → settled → closed; open → merged |
| orders | M05 Order entry and fulfillment | open → submitted → fulfilled → closed; open → cancelled; submitted → cancelled |
| tickets | M06 Kitchen and barista display | queued → acknowledged → preparing → ready → handed_over; queued → cancelled |
| checks | M07 Checks, splitting and receipts | open → partially_paid → settled; open → settled; open → split → closed |
| tenders | M08 Payments and refunds | pending → verified → applied; pending → failed; pending → uncertain; uncertain → verified |
| refunds | M08 Payments and refunds | requested → approved → submitted → confirmed; submitted → uncertain; uncertain → confirmed |
| prep_batches | M09 Recipes and batch preparation | draft → posted → reversed |
| purchase_orders | M11 Purchasing and branch transfers | draft → submitted → approved → received → closed |
| goods_receipts | M11 Purchasing and branch transfers | draft → posted → reversed |
| transfers | M11 Purchasing and branch transfers | draft → dispatched → received; dispatched → disputed; disputed → received |
| counts | M12 Waste and stock counts | planned → frozen → counted → reviewed → closed |
| adjustments | M12 Waste and stock counts | requested → approved → posted |
| dispatches | M14 Pickup and delivery | ready → dispatched → delivered |
| shifts | M15 Shift close and accounting | open → counted → closed |
| imports | M16 Reporting and audit | staged → validated → committed; staged → rejected |


[View diagram — Orders lifecycle](#oorder_state--orders-lifecycle)


[View diagram — Tickets lifecycle](#oticket_state--tickets-lifecycle)


[View diagram — Checks lifecycle](#ocheck_state--checks-lifecycle)


## Appendix I. Sample Business Data and Transaction Scenarios


The names, menu amounts, tax examples and order references are fictional. At PP01, cashier Chan Lina opens a USD drawer with USD 50. Order A017 contains two USD 3 large iced lattes, one USD 0.50 extra shot on the first latte and one USD 4.50 sandwich. A promotion deducts USD 1. The baseline uses zero service and tax. Additional scenarios use independent test resets.

| Fixture | Calculation | Verified target |
|---|---|---|
| Bill | 2 × USD 3 + USD 0.50 + USD 4.50 − USD 1 | USD 10 due |
| Tender | USD 4 cash + USD 6 verified QR | USD 10 settled, zero outstanding |
| Coffee | 2 × 18 g + 9 g for one extra shot | 45 g issued, 1955 g remain from 2000 g |
| Milk | 2 × 180 ml | 360 ml dairy, or 180 ml dairy and 180 ml oat if one substitute is selected |
| Coffee cost | USD 24 / 2000 g × 45 g | USD 0.54 for the coffee component alone |
| Three guests | USD 3.33 + 3.33 + 3.34 | USD 10 allocated exactly |
| Charge exercise | USD 10 + USD 0.50 service, then example 10% tax on USD 10.50 | USD 1.05 tax and USD 11.55 payable |
| Foreign tender | USD 10 × 4000 KHR/USD | KHR 40000 |
| Drawer | USD 50 + 4 − 2 | USD 52 expected, USD 51 counted, USD 1 shortage |
| Batch yield | USD 4.50 divided by 900 ml | USD 0.005 per ml, so a 20 ml portion costs USD 0.10 |

## Appendix J. Environment Variable and Configuration Specifications


| Setting | Proposed example | Implementation control |
|---|---|---|
| DEFAULT_ZONE | Asia/Phnom_Penh | Derive outlet-local calendar and reporting date. |
| TRADING_CUTOFF | 04:00 | Version changes without reopening a prior day. |
| STATION_ACK_SECONDS | 30 | Escalate missed delivery to the expediter. |
| SERVICE_MODE | Counter prepay, table postpay | Apply configured release and settlement sequence. |
| PROVIDER_KEY_ID | Secret alias | Verify callbacks and retain key versions. |
| DATABASE_URL / REDIS_URL | Private service references | Separate API and worker privileges. |
| OUTPUT_PROFILE | Outlet-specific device pairing | Bind KDS, guest print, kitchen fallback and register. |

## Appendix K. Business Document Templates


The guest receipt includes outlet, business date, unique reference, item and size, priced options, discounts, service charge, tax, currency, tender and change. Kitchen slips show destination, order, table or pickup, timestamp, edited quantities, options, preparation instructions and revision. Use a conspicuous change or cancellation label for amendments. A public pickup notice uses only the pickup code and counter. Closing sheets identify opening cash, paid-in and paid-out amounts, refunds, drops, expected and counted sums, variance and reviewer.

## Appendix L. Data Migration and Reconciliation Plan


Inventory legacy outlet codes, menu variants, ingredient units, recipes, opening lots, outstanding checks, customer points and unsettled provider references. Import in dependency order into staging and retain source-to-target keys. Reject orphan components, conflicting prices, ambiguous units and duplicate provider IDs. Verify ten representative recipes and reconcile opening stock, point balances, cash and unpaid orders by outlet. Freeze legacy posting, apply the final delta, rehearse a real device workflow with test funds and obtain separate stock and finance sign-off. Preserve a rollback snapshot and reconcile any external activity before resuming on either system.

## Appendix M. Outstanding Stakeholder Decisions and Assumptions


| Decision | Proposed baseline | Owner and status |
|---|---|---|
| Scope | ICT BMC, Cambodia. Multi-outlet cafés and restaurants with dine-in, takeaway and delivery partner intake | Business owner, pending |
| Service policy | Counter payment before firing, dine-in payment after service, explicit pickup readiness, 04:00 trading cutoff | Outlet manager, pending |
| Production and stock | Issue ingredients at preparation start. Verify actual recipes, yields, lot allocation, shortages, remakes and waste policy | Bar and kitchen leads, pending |
| Commercial policy | Approve discounts, loyalty earning, comp limits, refund rules, fees and allocation rounding | Finance lead, pending |
| Localization | English and Khmer, USD and KHR, Asia/Phnom_Penh. Confirm applicable tax, service charges, receipts and exchange source | Local adviser and finance lead, pending |
| Vendors | Select supported payment and QR providers, delivery integration, printer models, display terminals and messaging providers | Integration lead, pending |
| Continuity | Confirm on-premises or cloud topology, manual outage process, acceptable downtime and recovery tests | Operations lead, pending |
| Technology | Next.js, TypeScript, Tailwind CSS, shadcn/ui, FastAPI, Pydantic, SQLAlchemy 2, PostgreSQL RLS, Redis, MinIO/S3, Docker Compose, JWT and RBAC | Technical lead, pending |
| Personal data | Define customer contact and delivery retention, export approval and disposal holds | Privacy lead, pending |

## Appendix N. Requirements Coverage Summary and Quality Control Report


### N.1 Coverage Summary (actual counts generated from the registry)


| Item | Count |
|---|---|
| Modules | 16 |
| Functional requirements (total) | 136 |
| — Mandatory | 136 |
| — Optional | 0 |
| Business rules | 39 |
| Non-functional requirements | 45 |
| Security requirements | 30 |
| Localization requirements | 5 |
| Database tables | 64 |
| Database columns (table-specific) | 357 |
| API resources | 65 |
| API endpoints | 395 |
| Permission codes | 224 |
| Roles | 12 |
| UI screens | 70 |
| Wireframes | 13 |
| Business workflows | 15 |
| Reports | 18 |
| Acceptance criteria (FR + NFR + SEC) | 211 |
| Given-When-Then test scenarios | 86 |
| Acceptance test cases (AT, one per FR) | 136 |
| Journal examples (all balanced) | 6 |
| Integration requirements | 7 |
| Figures (including wireframes) | 40 |
| Mandatory FRs with explicit GWT scenarios | 69 |
| Mandatory FRs without a UI screen (backend-only) | 0 |


### N.2 Internal Consistency Checks


The checks below were executed automatically by the document generator before export. "FAIL" items, if any, are listed with detail and are tracked in Appendix M.

| Check | Result | Detail |
|---|---|---|
| All foreign keys reference defined tables | Pass |  |
| No FLOAT/DOUBLE/REAL types in data dictionary | Pass |  |
| Monetary columns use exact NUMERIC types | Pass |  |
| Every document table has defined status transitions (Appendix H) | Pass |  |
| State diagram order_state uses only statuses defined for orders | Pass |  |
| State diagram ticket_state uses only statuses defined for tickets | Pass |  |
| State diagram check_state uses only statuses defined for checks | Pass |  |
| Resource table exists (65 items) | Pass |  |
| Every API permission code is granted to at least one role in the matrix | Pass |  |
| Business rule IDs unique | Pass | 39 rules |
| All API references in FRs resolve to defined endpoints | Pass | [] |
| All table references in FRs exist in the data dictionary | Pass | [] |
| All business-rule references in FRs exist | Pass | [] |
| FR IDs unique and sequential | Pass |  |
| All mandatory FRs use "The system shall" | Pass |  |
| All 16 modules have functional requirements | Pass |  |
| Every UI screen maps to at least one backend endpoint | Pass |  |
| All test-scenario traces resolve to endpoints or business rules | Pass | [] |
| Workflow WF-01 API references resolve | Pass |  |
| Workflow WF-01 traces to at least one FR | Pass |  |
| Workflow WF-02 API references resolve | Pass |  |
| Workflow WF-02 traces to at least one FR | Pass |  |
| Workflow WF-03 API references resolve | Pass |  |
| Workflow WF-03 traces to at least one FR | Pass |  |
| Workflow WF-04 API references resolve | Pass |  |
| Workflow WF-04 traces to at least one FR | Pass |  |
| Workflow WF-05 API references resolve | Pass |  |
| Workflow WF-05 traces to at least one FR | Pass |  |
| Workflow WF-06 API references resolve | Pass |  |
| Workflow WF-06 traces to at least one FR | Pass |  |
| Workflow WF-07 API references resolve | Pass |  |
| Workflow WF-07 traces to at least one FR | Pass |  |
| Workflow WF-08 API references resolve | Pass |  |
| Workflow WF-08 traces to at least one FR | Pass |  |
| Workflow WF-09 API references resolve | Pass |  |
| Workflow WF-09 traces to at least one FR | Pass |  |
| Workflow WF-10 API references resolve | Pass |  |
| Workflow WF-10 traces to at least one FR | Pass |  |
| Workflow WF-11 API references resolve | Pass |  |
| Workflow WF-11 traces to at least one FR | Pass |  |
| Workflow WF-12 API references resolve | Pass |  |
| Workflow WF-12 traces to at least one FR | Pass |  |
| Workflow WF-13 API references resolve | Pass |  |
| Workflow WF-13 traces to at least one FR | Pass |  |
| Workflow WF-14 API references resolve | Pass |  |
| Workflow WF-14 traces to at least one FR | Pass |  |
| Workflow WF-15 API references resolve | Pass |  |
| Workflow WF-15 traces to at least one FR | Pass |  |
| All journal examples are balanced (Σ debit = Σ credit) | Pass | 6 examples checked |
| Every table appears in at least one module ERD | Pass |  |
| All ERD entities are defined tables | Pass |  |
| Every table appears exactly once in Section 10.2 | Pass |  |
| All report source tables are defined | Pass | [] |
| Every mandatory FR has an acceptance criterion | Pass |  |
| Every mandatory FR has an acceptance test case (AT) in the RTM | Pass | 136 AT cases |
| Every business rule is referenced by at least one FR or test | Pass |  |
| Every FR ID referenced in the document exists | Pass |  |
| Every API ID referenced in the document exists | Pass |  |
| Every business rule ID referenced in the document exists | Pass |  |
| Every UI screen ID referenced exists | Pass |  |
| Every test scenario ID referenced exists | Pass |  |
| Declared coverage counts equal registry counts | Pass | FR 136, BR 39, tables 64, endpoints 395, screens 70, workflows 15, reports 18, TS 86 |


### N.3 Backend-Only Requirements


These mandatory requirements have no dedicated screen because they are enforced in the backend or by infrastructure; they are verified through API and integration tests: .

## Appendix O. Mermaid Diagram Source


The rendered figures in this document were produced from the Mermaid definitions below. Keep them under version control with the requirement registry and re-render when the specification changes. Wireframes are produced from HTML mock-ups and are not Mermaid diagrams.

### O.context — System context of the Café POS / Food & Beverage POS


```mermaid
flowchart TB
  N0["Cashier and servers"]
  N1["POS service"]
  N2["Kitchen and bar"]
  N3["Delivery partner"]
  N4["Payment provider"]
  N5["Finance and stock"]
  N0 --> N1
  N1 --> N2
  N3 --> N1
  N1 --> N4
  N1 --> N5
```

### O.modules — Module dependency map


```mermaid
flowchart TB
  N0["Menu and recipe"]
  N1["Order revision"]
  N2["Station ticket"]
  N3["Preparation start"]
  N4["Lot issue"]
  N5["Check"]
  N6["Tender"]
  N7["Receipt"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N1 --> N5
  N5 --> N6
  N6 --> N7
```

### O.erd_core — Conceptual ERD of core entities


```mermaid
erDiagram
    outlets ||--o{ terminals : ""
    terminals ||--o{ orders : ""
    orders ||--o{ order_lines : ""
    variants ||--o{ order_lines : ""
    order_lines ||--o{ line_options : ""
    orders ||--o{ tickets : ""
    tickets ||--o{ ticket_items : ""
    order_lines ||--o{ ticket_items : ""
    orders ||--o{ checks : ""
    checks ||--o{ check_lines : ""
    order_lines ||--o{ check_lines : ""
    checks ||--o{ tenders : ""
    ticket_items |o--o{ usage_events : ""
    lots ||--o{ usage_events : ""
    movements ||--o{ usage_events : ""
    lots ||--o{ movements : ""
```

### O.erd_02 — ERD — Outlet administration


```mermaid
erDiagram
    outlets ||--o{ terminals : ""
    users ||--o{ grants : ""
    outlets ||--o{ grants : ""
```

### O.erd_03 — ERD — Menu and modifiers


```mermaid
erDiagram
    stations ||--o{ menu_items : ""
    menu_items ||--o{ variants : ""
    menu_items ||--o{ modifier_groups : ""
    modifier_groups ||--o{ options : ""
```

### O.erd_04 — ERD — Prices, deals and charges


```mermaid
erDiagram
    outlets ||--o{ price_books : ""
    outlets ||--o{ charges : ""
    order_lines ||--o{ overrides : ""
    users ||--o{ overrides : ""
    users |o--o{ overrides : ""
```

### O.erd_05 — ERD — Tables and guest service


```mermaid
erDiagram
    outlets ||--o{ areas : ""
    areas ||--o{ dining_tables : ""
    dining_tables ||--o{ table_sessions : ""
    users ||--o{ table_sessions : ""
    table_sessions ||--o{ seat_allocations : ""
    order_lines ||--o{ seat_allocations : ""
```

### O.erd_06 — ERD — Order entry and fulfillment


```mermaid
erDiagram
    terminals ||--o{ orders : ""
    table_sessions |o--o{ orders : ""
    customers |o--o{ orders : ""
    orders ||--o{ order_lines : ""
    variants ||--o{ order_lines : ""
    recipes |o--o{ order_lines : ""
    order_lines ||--o{ line_options : ""
    orders ||--o{ handoffs : ""
    variants ||--o{ recipes : ""
```

### O.erd_07 — ERD — Kitchen and barista display


```mermaid
erDiagram
    orders ||--o{ order_lines : ""
    outlets ||--o{ stations : ""
    stations ||--o{ tickets : ""
    orders ||--o{ tickets : ""
    tickets ||--o{ ticket_items : ""
    order_lines ||--o{ ticket_items : ""
    ticket_items ||--o{ remakes : ""
    users ||--o{ remakes : ""
    ticket_items |o--o{ remakes : ""
    users ||--o{ remakes : ""
```

### O.erd_08 — ERD — Checks, splitting and receipts


```mermaid
erDiagram
    orders ||--o{ order_lines : ""
    orders ||--o{ checks : ""
    checks ||--o{ check_lines : ""
    order_lines ||--o{ check_lines : ""
    checks ||--o{ splits : ""
    checks ||--o{ splits : ""
    checks ||--o{ receipts : ""
```

### O.erd_09 — ERD — Payments and refunds


```mermaid
erDiagram
    checks ||--o{ tenders : ""
    shifts ||--o{ tenders : ""
    fx_rates |o--o{ tenders : ""
    tenders |o--o{ payment_events : ""
    tenders ||--o{ refunds : ""
    users ||--o{ refunds : ""
    users |o--o{ refunds : ""
    checks ||--o{ refunds : ""
    users ||--o{ shifts : ""
```

### O.erd_10 — ERD — Recipes and batch preparation


```mermaid
erDiagram
    variants ||--o{ recipes : ""
    recipes ||--o{ components : ""
    ingredients ||--o{ components : ""
    recipes ||--o{ prep_batches : ""
    lots |o--o{ prep_batches : ""
    ticket_items |o--o{ usage_events : ""
    prep_batches |o--o{ usage_events : ""
    ingredients ||--o{ usage_events : ""
    lots ||--o{ usage_events : ""
    components |o--o{ usage_events : ""
    ingredients ||--o{ lots : ""
```

### O.erd_11 — ERD — Ingredients and outlet stock


```mermaid
erDiagram
    ingredients ||--o{ lots : ""
    locations ||--o{ lots : ""
    lots ||--o{ movements : ""
    outlets ||--o{ locations : ""
```

### O.erd_12 — ERD — Purchasing and branch transfers


```mermaid
erDiagram
    outlets ||--o{ locations : ""
    suppliers ||--o{ purchase_orders : ""
    outlets ||--o{ purchase_orders : ""
    purchase_orders ||--o{ goods_receipts : ""
    locations ||--o{ transfers : ""
    locations ||--o{ transfers : ""
    users ||--o{ transfers : ""
    users |o--o{ transfers : ""
```

### O.erd_13 — ERD — Waste and stock counts


```mermaid
erDiagram
    ingredients ||--o{ lots : ""
    locations ||--o{ lots : ""
    lots ||--o{ waste : ""
    ticket_items |o--o{ waste : ""
    locations ||--o{ counts : ""
    users ||--o{ counts : ""
    counts ||--o{ count_lines : ""
    ingredients ||--o{ count_lines : ""
    users ||--o{ count_lines : ""
    count_lines ||--o{ adjustments : ""
    users ||--o{ adjustments : ""
    users |o--o{ adjustments : ""
```

### O.erd_14 — ERD — Customers and loyalty


```mermaid
erDiagram
    customers ||--o{ point_events : ""
    checks ||--o{ point_events : ""
    loyalty_rules ||--o{ point_events : ""
    customers ||--o{ consents : ""
    users ||--o{ consents : ""
```

### O.erd_15 — ERD — Pickup and delivery


```mermaid
erDiagram
    orders ||--o{ channel_orders : ""
    orders ||--o{ pickup_queue : ""
    orders ||--o{ dispatches : ""
    channel_orders ||--o{ partner_settlements : ""
```

### O.erd_16 — ERD — Shift close and accounting


```mermaid
erDiagram
    shifts ||--o{ tenders : ""
    terminals ||--o{ shifts : ""
    users ||--o{ shifts : ""
    shifts ||--o{ cash_entries : ""
    tenders |o--o{ cash_entries : ""
    shifts ||--o{ closings : ""
    users |o--o{ closings : ""
```

### O.erd_17 — ERD — Reporting and audit


```mermaid
erDiagram
    users ||--o{ report_runs : ""
    terminals |o--o{ device_jobs : ""
    stations |o--o{ device_jobs : ""
```

### O.three_tier — Three-tier architecture with modular monolith backend


```mermaid
flowchart TB
  N0["Browser and KDS"]
  N1["FastAPI"]
  N2["PostgreSQL"]
  N3["Private artifacts"]
  N4["Job worker"]
  N5["Station adapter"]
  N0 --> N1
  N1 --> N2
  N1 --> N3
  N2 --> N4
  N4 --> N5
```

### O.deploy — Docker deployment architecture


```mermaid
flowchart TB
  N0["Ingress"]
  N1["Web"]
  N2["API"]
  N3["Private data"]
  N4["Backup"]
  N5["Worker"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N5 --> N3
```

### O.auth — Authentication and token sequence


```mermaid
flowchart TB
  N0["Staff identity"]
  N1["Verify session"]
  N2["Check outlet and shift"]
  N3["Grant station actions"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
```

### O.posting — Posting


```mermaid
flowchart TB
  N0["Order revision"]
  N1["Verify tenders"]
  N2["Settle check"]
  N3["Send tickets"]
  N4["Start item"]
  N5["Post ingredient issues"]
  N6["Receipt job"]
  N0 --> N1
  N1 --> N2
  N2 --> N3
  N3 --> N4
  N4 --> N5
  N2 --> N6
```

### O.nav — Application navigation map (top-level sidebar groups)


```mermaid
flowchart LR
  APP["FBPOS"]
  APP --> N0["Outlet administration > Outlets"]
  APP --> N1["Outlet administration > Terminals"]
  APP --> N2["Outlet administration > Users"]
  APP --> N3["Outlet administration > Grants"]
  APP --> N4["Menu and modifiers > Menu items"]
  APP --> N5["Menu and modifiers > Variants"]
  APP --> N6["Menu and modifiers > Modifier groups"]
  APP --> N7["Menu and modifiers > Options"]
  APP --> N8["Prices, deals and charges > Price books"]
  APP --> N9["Prices, deals and charges > Offers"]
  APP --> N10["Prices, deals and charges > Charges"]
  APP --> N11["Prices, deals and charges > Overrides"]
  APP --> N12["Tables and guest service > Areas"]
  APP --> N13["Tables and guest service > Dining tables"]
  APP --> N14["Tables and guest service > Table sessions"]
  APP --> N15["Tables and guest service > Seat allocations"]
  APP --> N16["Order entry and fulfillment > Orders"]
  APP --> N17["Order entry and fulfillment > Order lines"]
  APP --> N18["Order entry and fulfillment > Line options"]
  APP --> N19["Order entry and fulfillment > Handoffs"]
  APP --> N20["Kitchen and barista display > Stations"]
  APP --> N21["Kitchen and barista display > Tickets"]
  APP --> N22["Kitchen and barista display > Ticket items"]
  APP --> N23["Kitchen and barista display > Remakes"]
  APP --> N24["Checks, splitting and receipts > Checks"]
  APP --> N25["Checks, splitting and receipts > Check lines"]
  APP --> N26["Checks, splitting and receipts > Splits"]
  APP --> N27["Checks, splitting and receipts > Receipts"]
  APP --> N28["Payments and refunds > Tenders"]
  APP --> N29["Payments and refunds > Payment events"]
  APP --> N30["Payments and refunds > Refunds"]
  APP --> N31["Payments and refunds > Fx rates"]
  APP --> N32["Recipes and batch preparation > Recipes"]
  APP --> N33["Recipes and batch preparation > Components"]
  APP --> N34["Recipes and batch preparation > Prep batches"]
  APP --> N35["Recipes and batch preparation > Usage events"]
  APP --> N36["Ingredients and outlet stock > Ingredients"]
  APP --> N37["Ingredients and outlet stock > Lots"]
  APP --> N38["Ingredients and outlet stock > Movements"]
  APP --> N39["Ingredients and outlet stock > Locations"]
  APP --> N40["Purchasing and branch transfers > Suppliers"]
  APP --> N41["Purchasing and branch transfers > Purchase orders"]
  APP --> N42["Purchasing and branch transfers > Goods receipts"]
  APP --> N43["Purchasing and branch transfers > Transfers"]
  APP --> N44["Waste and stock counts > Waste"]
  APP --> N45["Waste and stock counts > Counts"]
  APP --> N46["Waste and stock counts > Count lines"]
  APP --> N47["Waste and stock counts > Adjustments"]
  APP --> N48["Customers and loyalty > Customers"]
  APP --> N49["Customers and loyalty > Loyalty rules"]
  APP --> N50["Customers and loyalty > Point events"]
  APP --> N51["Customers and loyalty > Consents"]
  APP --> N52["Pickup and delivery > Channel orders"]
  APP --> N53["Pickup and delivery > Pickup queue"]
  APP --> N54["Pickup and delivery > Dispatches"]
  APP --> N55["Pickup and delivery > Partner settlements"]
  APP --> N56["Shift close and accounting > Shifts"]
  APP --> N57["Shift close and accounting > Cash entries"]
  APP --> N58["Shift close and accounting > Closings"]
  APP --> N59["Shift close and accounting > Journals"]
  APP --> N60["Reporting and audit > Report runs"]
  APP --> N61["Reporting and audit > Audit events"]
  APP --> N62["Reporting and audit > Imports"]
  APP --> N63["Reporting and audit > Device jobs"]
  APP --> N65["Order entry and fulfillment > Quick sale"]
  APP --> N66["Kitchen and barista display > Expediter view"]
  APP --> N67["Checks, splitting and receipts > Split and settle"]
  APP --> N68["Shift close and accounting > Close register"]
  APP --> N69["Ingredients and outlet stock > Replenishment"]
```

### O.order_state — Orders lifecycle


```mermaid
stateDiagram-v2
  open --> submitted
  submitted --> fulfilled
  fulfilled --> closed
  open --> cancelled
  submitted --> cancelled
```

### O.ticket_state — Tickets lifecycle


```mermaid
stateDiagram-v2
  queued --> acknowledged
  acknowledged --> preparing
  preparing --> ready
  ready --> handed_over
  queued --> cancelled
```

### O.check_state — Checks lifecycle


```mermaid
stateDiagram-v2
  open --> partially_paid
  partially_paid --> settled
  open --> settled
  open --> split
  split --> closed
```
