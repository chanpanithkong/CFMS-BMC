# Traceability — ICTBMC-FBPOS-SRS-2026-001

Every mandatory functional requirement, the acceptance criterion that proves it, and the automated test for that criterion.
Run them with `cd backend && python -m pytest -q`. Last full run: 2026-12-25, 167 passed.

The tests exercise the API on SQLite. The migrations, a counter sale, bill splitting and all menu pages were also checked by hand-scripted browser runs on PostgreSQL 18.

## Functional requirements

### M01 Outlet administration

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-001 | Assign each outlet its own trading-day cutoff and time zone | AC-001 | `test_ac_m01_m04.py::test_ac_001_sale_before_cutoff_belongs_to_previous_day` | done |  |
| FR-002 | Protect the historical outlet identity on receipts | AC-002 | `test_ac_m01_m04.py::test_ac_002_renaming_outlet_keeps_issued_receipt` | done |  |
| FR-003 | Pair a register to one approved outlet | AC-003 | `test_ac_m01_m04.py::test_ac_003_terminal_cannot_open_drawer_at_other_outlet` | done |  |
| FR-004 | Invalidate a retired terminal's active access | AC-004 | `test_ac_m01_m04.py::test_ac_004_revoked_terminal_is_refused` | done |  |
| FR-005 | Disable active staff sessions after account suspension | AC-005 | `test_ac_m01_m04.py::test_ac_005_suspension_ends_every_session` | done |  |
| FR-006 | Require a second factor for administrative work | AC-006 | `test_ac_m01_m04.py::test_ac_006_password_only_session_cannot_change_permissions` | done |  |
| FR-007 | Restrict staff duties by active outlet and role | AC-007 | `test_ac_m01_m04.py::test_ac_007_barista_cannot_read_other_outlet_payments` | done |  |
| FR-008 | Expire temporary cover at the configured instant | AC-008 | `test_ac_m01_m04.py::test_ac_008_cover_ends_at_the_exact_instant` | done |  |

### M02 Menu and modifiers

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-009 | Publish bilingual menu names and a preparation destination | AC-009 | `test_ac_m01_m04.py::test_ac_009_menu_item_is_bilingual_under_one_id` | done |  |
| FR-010 | Keep retired dishes on historical checks | AC-010 | `test_ac_m01_m04.py::test_ac_010_retired_item_leaves_new_orders_but_not_receipts` | done |  |
| FR-011 | Resolve the price and recipe for the selected size | AC-011 | `test_ac_m01_m04.py::test_ac_011_size_decides_price_and_recipe` | done |  |
| FR-012 | Prevent accidental substitutions between sizes | AC-012 | `test_ac_m01_m04.py::test_ac_012_sold_out_size_leaves_the_other` | done |  |
| FR-013 | Enforce minimum and maximum option counts before sending | AC-013 | `test_ac_m01_m04.py::test_ac_013_required_choice_rejects_none_and_two` | done |  |
| FR-014 | Preserve display order for fast counter entry | AC-014 | `test_ac_m01_m04.py::test_ac_014_milk_group_comes_before_extras` | done |  |
| FR-015 | Carry the charged option and its ingredient changes into preparation | AC-015 | `test_ac_m01_m04.py::test_ac_015_extra_shot_adds_price_and_coffee` | done |  |
| FR-016 | Replace the default ingredient when an alternative is selected | AC-016 | `test_ac_m01_m04.py::test_ac_016_oat_replaces_dairy` | done |  |
| FR-017 | Channel availability | AC-017 | `test_ac_m01_m04.py::test_ac_017_item_outside_its_hours_cannot_be_ordered` | done |  |
| FR-018 | Meal deal routing | AC-018 | `test_ac_m01_m04.py::test_ac_018_combo_is_one_charge_and_two_station_items` | done |  |

### M03 Prices, deals and charges

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-019 | Resolve a single effective price book by channel, outlet and time | AC-019 | `test_ac_m01_m04.py::test_ac_019_delivery_price_does_not_reach_the_dining_room` | done |  |
| FR-020 | Reject overlapping rules with identical priority | AC-020 | `test_ac_m01_m04.py::test_ac_020_overlapping_books_with_same_priority_are_refused` | done |  |
| FR-021 | Apply one eligible offer to qualifying quantities under a declared stacking policy | AC-021 | `test_ac_m01_m04.py::test_ac_021_two_drinks_earn_one_dollar_once` | done |  |
| FR-022 | Use a half-open promotional window | AC-022 | `test_ac_m01_m04.py::test_ac_022_offer_is_over_at_its_end_instant` | done |  |
| FR-023 | Calculate service charges using the configured discounted base | AC-023 | `test_ac_m01_m04.py::test_ac_023_service_charge_on_discounted_base` | done |  |
| FR-024 | Separate inclusive tax from additional tax | AC-024 | `test_ac_m01_m04.py::test_ac_024_inclusive_tax_is_extracted` | done |  |
| FR-025 | Require independent approval above the cashier's discount ceiling | AC-025 | `test_ac_m01_m04.py::test_ac_025_discount_above_ceiling_waits_for_someone_else` | done |  |
| FR-026 | Retain the exact before-and-after amounts | AC-026 | `test_ac_m01_m04.py::test_ac_026_override_keeps_before_after_and_author` | done |  |

### M04 Tables and guest service

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-027 | Group tables by outlet and service area | AC-027 | `test_ac_m01_m04.py::test_ac_027_area_filter_shows_only_its_tables` | done |  |
| FR-028 | Retire an empty area without removing table history | AC-028 | `test_ac_m01_m04.py::test_ac_028_closed_area_stays_on_past_visits` | done |  |
| FR-029 | Serialize opening a table session across serving devices | AC-029 | `test_ac_m01_m04.py::test_ac_029_two_devices_open_one_session` | done |  |
| FR-030 | Warn before seating more guests than configured capacity | AC-030 | `test_ac_m01_m04.py::test_ac_030_too_many_guests_needs_acknowledgement` | done |  |
| FR-031 | Transfer an open party without reissuing sent food | AC-031 | `test_ac_m01_m04.py::test_ac_031_moving_a_party_sends_nothing_again` | done |  |
| FR-032 | Combine compatible open sessions while preserving origin references | AC-032 | `test_ac_m01_m04.py::test_ac_032_merge_keeps_both_origins` | done |  |
| FR-033 | Assign individual items to guest seats for bill splitting | AC-033 | `test_ac_m01_m04.py::test_ac_033_one_of_two_drinks_moves_to_seat_two` | done |  |
| FR-034 | Retain unassigned shared items until explicitly allocated | AC-034 | `test_ac_m01_m04.py::test_ac_034_split_by_seat_waits_for_shared_items` | done |  |

### M05 Order entry and fulfillment

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-035 | Support dine-in, takeaway and delivery with channel-specific required fields | AC-035 | `test_ac_m05_m08.py::test_ac_035_each_channel_has_its_own_required_fields` | done |  |
| FR-036 | Send only unsent changes on the next submission | AC-036 | `test_ac_m05_m08.py::test_ac_036_second_send_releases_only_the_new_item` | done |  |
| FR-037 | Snapshot price, route and requested preparation for each order line | AC-037 | `test_ac_m05_m08.py::test_ac_037_later_price_leaves_the_sent_line` | done |  |
| FR-038 | Preserve the original revision when editing sent food | AC-038 | `test_ac_m05_m08.py::test_ac_038_amending_sent_food_links_revisions` | done |  |
| FR-039 | Persist each option separately from free-text instructions | AC-039 | `test_ac_m05_m08.py::test_ac_039_option_and_note_are_separate_on_the_ticket` | done |  |
| FR-040 | Reject options belonging to another menu item | AC-040 | `test_ac_m05_m08.py::test_ac_040_option_of_another_item_is_refused` | done |  |
| FR-041 | Show completed and outstanding station items before handoff | AC-041 | `test_ac_m05_m08.py::test_ac_041_order_shows_ready_and_outstanding_items` | done |  |
| FR-042 | Record the person and time responsible for release | AC-042 | `test_ac_m05_m08.py::test_ac_042_repeated_pickup_confirmation_is_one_handoff` | done |  |
| FR-043 | Payment and release sequence | AC-043 | `test_ac_m05_m08.py::test_ac_043_prepaid_order_waits_for_full_payment` | done |  |
| FR-044 | Special preparation notes | AC-044 | `test_ac_m05_m08.py::test_ac_044_flagged_note_stays_pending_until_acknowledged` | done |  |

### M06 Kitchen and barista display

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-045 | Route drinks and hot food to distinct assigned preparation stations | AC-045 | `test_ac_m05_m08.py::test_ac_045_drinks_and_food_reach_their_own_station` | done |  |
| FR-046 | Use an approved fallback route when the display is unavailable | AC-046 | `test_ac_m05_m08.py::test_ac_046_offline_display_queues_one_fallback_print` | done |  |
| FR-047 | Deduplicate ticket dispatch by order, station and send revision | AC-047 | `test_ac_m05_m08.py::test_ac_047_repeated_send_leaves_one_ticket_per_station` | done |  |
| FR-048 | Retain elapsed preparation time across screen refresh | AC-048 | `test_ac_m05_m08.py::test_ac_048_elapsed_time_survives_a_refresh` | done |  |
| FR-049 | Commit one preparation start and one ingredient issue per item revision | AC-049 | `test_ac_m05_m08.py::test_ac_049_two_devices_start_one_latte_once` | done |  |
| FR-050 | Distinguish cancellation before preparation from disposal after start | AC-050 | `test_ac_m05_m08.py::test_ac_050_cancel_before_start_costs_nothing_after_start_is_a_loss` | done |  |
| FR-051 | Link a replacement to its original preparation item and reason | AC-051 | `test_ac_m05_m08.py::test_ac_051_remake_links_to_original_without_a_charge` | done |  |
| FR-052 | Charge inventory for actual replacement consumption | AC-052 | `test_ac_m05_m08.py::test_ac_052_both_preparations_use_ingredients` | done |  |
| FR-053 | Prep delay escalation | AC-053 | `test_ac_m05_m08.py::test_ac_053_ticket_shows_acknowledgement_and_total_time` | done |  |
| FR-054 | Recover missed station work | AC-054 | `test_ac_m05_m08.py::test_ac_054_reconnected_screen_keeps_the_original_send` | done |  |

### M07 Checks, splitting and receipts

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-055 | Recalculate amounts from server-side line and pricing snapshots | AC-055 | `test_ac_m05_m08.py::test_ac_055_bill_is_recalculated_from_server_prices` | done |  |
| FR-056 | Block closure while any unapplied balance remains | AC-056 | `test_ac_m05_m08.py::test_ac_056_part_paid_bill_stays_open` | done |  |
| FR-057 | Allocate each ordered quantity once across active checks | AC-057 | `test_ac_m05_m08.py::test_ac_057_split_quantity_cannot_be_allocated_twice` | done |  |
| FR-058 | Distribute order discounts without losing the final minor unit | AC-058 | `test_ac_m05_m08.py::test_ac_058_discount_shares_add_up_to_the_cent` | done |  |
| FR-059 | Split an open check by guest, selected item or amount | AC-059 | `test_ac_m05_m08.py::test_ac_059_ten_dollars_three_ways` | done | Equal, by item, by amount and by guest seat, on /bil/workspace. |
| FR-060 | Protect paid portions from reassignment | AC-060 | `test_ac_m05_m08.py::test_ac_060_paid_share_is_protected` | done |  |
| FR-061 | Generate one numbered final receipt for each settled check | AC-061 | `test_ac_m05_m08.py::test_ac_061_preview_uses_no_receipt_number` | done | Khmer text prints, but stacked letters are not shaped correctly in PDFs (see NFR-26). |
| FR-062 | Reprint a historical receipt without posting another tender | AC-062 | `test_ac_m05_m08.py::test_ac_062_reprint_keeps_number_and_drawer` | done |  |
| FR-063 | Complimentary item | AC-063 | `test_ac_m05_m08.py::test_ac_063_complimentary_latte_still_uses_coffee` | done |  |
| FR-064 | Close split parents | AC-064 | `test_ac_m05_m08.py::test_ac_064_paid_shares_report_once_and_free_the_table` | done |  |

### M08 Payments and refunds

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-065 | Settle a check using a combination of verified tenders | AC-065 | `test_ac_m05_m08.py::test_ac_065_cash_and_qr_settle_one_bill` | done |  |
| FR-066 | Separate cash received from cash applied | AC-066 | `test_ac_m05_m08.py::test_ac_066_change_is_received_less_applied` | done |  |
| FR-067 | Authenticate provider events and match merchant, amount and currency | AC-067 | `test_ac_m05_m08.py::test_ac_067_only_a_matching_signed_event_pays` | done | No live provider is connected; webhook and test mode only (INT-01). |
| FR-068 | Record a successful callback only once | AC-068 | `test_ac_m05_m08.py::test_ac_068_identical_callbacks_apply_once` | done |  |
| FR-069 | Cap approved refunds by the remaining captured amount | AC-069 | `test_ac_m05_m08.py::test_ac_069_refunds_cannot_exceed_what_is_left` | done |  |
| FR-070 | Keep financial refunds independent of ingredient returns | AC-070 | `test_ac_m05_m08.py::test_ac_070_refund_returns_no_ingredients` | done |  |
| FR-071 | Snapshot the authorized conversion rate with each foreign tender | AC-071 | `test_ac_m05_m08.py::test_ac_071_riel_payment_keeps_its_rate` | done |  |
| FR-072 | Preserve transaction rate after subsequent currency changes | AC-072 | `test_ac_m05_m08.py::test_ac_072_new_rate_leaves_old_receipt` | done |  |

### M09 Recipes and batch preparation

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-073 | Version recipes before changing their ingredient requirements | AC-073 | `test_ac_m09_m12.py::test_ac_073_sent_latte_keeps_its_recipe_revision` | done |  |
| FR-074 | Prevent two effective recipes for the same variant and preparation time | AC-074 | `test_ac_m09_m12.py::test_ac_074_two_live_recipes_cannot_overlap` | done |  |
| FR-075 | Convert each recipe component to the ingredient's base unit | AC-075 | `test_ac_m09_m12.py::test_ac_075_litres_are_deducted_as_millilitres` | done |  |
| FR-076 | Reject an incompatible unit without an approved conversion | AC-076 | `test_ac_m09_m12.py::test_ac_076_grams_of_milk_are_refused` | done |  |
| FR-077 | Consume source lots and create the actual prepared yield together | AC-077 | `test_ac_m09_m12.py::test_ac_077_batch_consumes_inputs_and_creates_its_yield` | done |  |
| FR-078 | Use actual yield to calculate the prepared unit cost | AC-078 | `test_ac_m09_m12.py::test_ac_078_unit_cost_uses_actual_yield` | done |  |
| FR-079 | Apply the frozen recipe and selected substitutions at preparation start | AC-079 | `test_ac_m09_m12.py::test_ac_079_two_lattes_and_a_shot_use_45_grams` | done |  |
| FR-080 | Reverse only an authorized unconsumed issue | AC-080 | `test_ac_m09_m12.py::test_ac_080_duplicate_manual_issue_is_reversed_once` | done |  |

### M10 Ingredients and outlet stock

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-081 | Track each ingredient in its designated base unit and purchase pack size | AC-081 | `test_ac_m09_m12.py::test_ac_081_two_bags_become_2000_grams` | done |  |
| FR-082 | Flag available stock at or below its configured reorder point | AC-082 | `test_ac_m09_m12.py::test_ac_082_stock_below_threshold_is_flagged` | done |  |
| FR-083 | Allocate eligible lots in earliest-expiry order with a stable tie-breaker | AC-083 | `test_ac_m09_m12.py::test_ac_083_earliest_expiry_goes_first` | done |  |
| FR-084 | Exclude quarantined or expired lots from allocation | AC-084 | `test_ac_m09_m12.py::test_ac_084_quarantined_and_expired_lots_do_not_count` | done |  |
| FR-085 | Append signed movements for receipts, usage, transfer, waste and approved adjustments | AC-085 | `test_ac_m09_m12.py::test_ac_085_balance_is_the_sum_of_movements` | done |  |
| FR-086 | Preserve original movements when correcting an error | AC-086 | `test_ac_m09_m12.py::test_ac_086_reversal_keeps_both_entries` | done |  |
| FR-087 | Separate store, prep, quarantine and transit balances | AC-087 | `test_ac_m09_m12.py::test_ac_087_receipt_goes_to_the_store_only` | done |  |
| FR-088 | Prevent retirement while any ingredient balance remains | AC-088 | `test_ac_m09_m12.py::test_ac_088_location_with_stock_cannot_be_retired` | done |  |

### M11 Purchasing and branch transfers

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-089 | Require an approved supplier for new purchase commitments | AC-089 | `test_ac_m09_m12.py::test_ac_089_suspended_supplier_gets_no_new_order` | done |  |
| FR-090 | Retain historic delivery references after suspension | AC-090 | `test_ac_m09_m12.py::test_ac_090_old_receipt_still_names_the_supplier` | done |  |
| FR-091 | Authorize order quantities and prices before receiving | AC-091 | `test_ac_m09_m12.py::test_ac_091_unapproved_order_receives_nothing` | done |  |
| FR-092 | Track outstanding quantities after partial receipt | AC-092 | `test_ac_m09_m12.py::test_ac_092_partial_delivery_leaves_the_rest_outstanding` | done |  |
| FR-093 | Post received ingredients and cost by accepted quantity and pack conversion | AC-093 | `test_ac_m09_m12.py::test_ac_093_receipt_is_valued_by_accepted_packs` | done |  |
| FR-094 | Deduplicate supplier delivery references within a merchant | AC-094 | `test_ac_m09_m12.py::test_ac_094_delivery_note_counts_once` | done |  |
| FR-095 | Track stock between dispatch and destination acceptance | AC-095 | `test_ac_m09_m12.py::test_ac_095_dispatched_stock_sits_in_transit` | done |  |
| FR-096 | Keep unresolved differences visible at the destination | AC-096 | `test_ac_m09_m12.py::test_ac_096_short_receipt_stays_open_as_a_difference` | done |  |

### M12 Waste and stock counts

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-097 | Distinguish unissued stock waste from ingredients already consumed in preparation | AC-097 | `test_ac_m09_m12.py::test_ac_097_discarded_latte_is_not_issued_twice` | done |  |
| FR-098 | Require a reason and unit for spoilage | AC-098 | `test_ac_m09_m12.py::test_ac_098_spoilage_needs_a_reason_and_unit` | done |  |
| FR-099 | Preserve a count snapshot and isolate movements after its cutoff | AC-099 | `test_ac_m09_m12.py::test_ac_099_later_delivery_is_not_in_the_snapshot` | done |  |
| FR-100 | Hide expected quantities from blind counters | AC-100 | `test_ac_m09_m12.py::test_ac_100_blind_counter_sees_no_expected_quantity` | done |  |
| FR-101 | Calculate variance as observed less expected in the base unit | AC-101 | `test_ac_m09_m12.py::test_ac_101_variance_is_observed_less_expected` | done |  |
| FR-102 | Track a second observation separately from the original | AC-102 | `test_ac_m09_m12.py::test_ac_102_recount_is_a_second_pass` | done |  |
| FR-103 | Require independent authorization for a stock correction | AC-103 | `test_ac_m09_m12.py::test_ac_103_requester_cannot_approve_the_correction` | done |  |
| FR-104 | Post one adjustment against an approved variance | AC-104 | `test_ac_m09_m12.py::test_ac_104_correction_posts_once` | done |  |

### M13 Customers and loyalty

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-105 | Allow anonymous sales without forcing loyalty enrollment | AC-105 | `test_ac_m13_m16.py::test_ac_105_anonymous_sale` | done |  |
| FR-106 | Review possible duplicates before merging customer profiles | AC-106 | `test_ac_m13_m16.py::test_ac_106_same_phone_is_flagged_not_merged` | done |  |
| FR-107 | Define eligible net spend and award rounding by program version | AC-107 | `test_ac_m13_m16.py::test_ac_107_ten_dollars_earn_ten_points` | done |  |
| FR-108 | Exclude service charge and tax when the program specifies net food value | AC-108 | `test_ac_m13_m16.py::test_ac_108_service_charge_earns_nothing` | done |  |
| FR-109 | Record award and redemption events once per business reference | AC-109 | `test_ac_m13_m16.py::test_ac_109_second_award_changes_nothing` | done |  |
| FR-110 | Reverse the appropriate points after a partial refund | AC-110 | `test_ac_m13_m16.py::test_ac_110_partial_refund_takes_points_back` | done |  |
| FR-111 | Separate pickup notices from promotional opt-ins | AC-111 | `test_ac_m13_m16.py::test_ac_111_marketing_opt_out_keeps_pickup_notice` | done |  |
| FR-112 | Verify current permission at dispatch | AC-112 | `test_ac_m13_m16.py::test_ac_112_permission_is_checked_when_sending` | done |  |

### M14 Pickup and delivery

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-113 | Deduplicate external orders using outlet, channel and partner reference | AC-113 | `test_ac_m13_m16.py::test_ac_113_same_partner_order_arrives_once` | done |  |
| FR-114 | Confirm availability and totals before accepting partner fulfillment | AC-114 | `test_ac_m13_m16.py::test_ac_114_unknown_item_goes_to_review` | done |  |
| FR-115 | Show a pickup reference without exposing guest details | AC-115 | `test_ac_m13_m16.py::test_ac_115_public_board_has_no_guest_details` | done |  |
| FR-116 | Remove collected orders promptly from the ready list | AC-116 | `test_ac_m13_m16.py::test_ac_116_collected_order_leaves_the_board` | done |  |
| FR-117 | Record courier handoff separately from delivery completion | AC-117 | `test_ac_m13_m16.py::test_ac_117_handover_to_courier_is_not_delivery` | done |  |
| FR-118 | Limit address visibility to authorized delivery staff | AC-118 | `test_ac_m13_m16.py::test_ac_118_kitchen_sees_no_address_or_phone` | done |  |
| FR-119 | Record platform fees separately from gross food sales | AC-119 | `test_ac_m13_m16.py::test_ac_119_fee_is_kept_apart_from_gross` | done |  |
| FR-120 | Flag missing or short provider settlement | AC-120 | `test_ac_m13_m16.py::test_ac_120_short_remittance_is_an_exception` | done |  |

### M15 Shift close and accounting

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-121 | Restrict a register and currency to one open drawer session | AC-121 | `test_ac_m13_m16.py::test_ac_121_one_open_drawer_per_till_and_currency` | done |  |
| FR-122 | Preserve outlet trading date across a midnight shift | AC-122 | `test_ac_m13_m16.py::test_ac_122_sale_after_midnight_stays_on_the_trading_day` | done |  |
| FR-123 | Post signed movements for cash sales, refunds, payouts and drops | AC-123 | `test_ac_m13_m16.py::test_ac_123_cash_sale_raises_expected_cash` | done |  |
| FR-124 | Exclude verified QR tenders from physical drawer amounts | AC-124 | `test_ac_m13_m16.py::test_ac_124_qr_does_not_touch_the_drawer` | done |  |
| FR-125 | Calculate drawer difference using cash movements and opening float | AC-125 | `test_ac_m13_m16.py::test_ac_125_difference_is_counted_less_expected` | done |  |
| FR-126 | Keep unexplained differences open for review | AC-126 | `test_ac_m13_m16.py::test_ac_126_unexplained_shortage_blocks_closing` | done |  |
| FR-127 | Balance each accounting export event within one currency | AC-127 | `test_ac_m13_m16.py::test_ac_127_sale_journal_balances_by_currency` | done |  |
| FR-128 | Preserve event identifiers on repeated exports | AC-128 | `test_ac_m13_m16.py::test_ac_128_export_again_keeps_journal_ids` | done |  |

### M16 Reporting and audit

| Requirement | Title | Criterion | Test | Status | Notes |
|---|---|---|---|---|---|
| FR-129 | Apply the assigned outlet and cost-visibility policy to reports | AC-129 | `test_ac_m13_m16.py::test_ac_129_viewer_cannot_report_on_another_outlet` | done |  |
| FR-130 | Retain filter and cutoff evidence for a saved report | AC-130 | `test_ac_m13_m16.py::test_ac_130_saved_report_does_not_change` | done |  |
| FR-131 | Log changes to prices, recipes, comps, voids, refunds and approvals | AC-131 | `test_ac_m13_m16.py::test_ac_131_comp_audit_names_everyone` | done |  |
| FR-132 | Avoid storing payment credentials in audit detail | AC-132 | `test_ac_m13_m16.py::test_ac_132_audit_holds_no_secrets` | done |  |
| FR-133 | Stage menu, recipe and opening inventory data before live activation | AC-133 | `test_ac_m13_m16.py::test_ac_133_missing_ingredient_blocks_the_batch` | done |  |
| FR-134 | Preserve stable source keys on replay | AC-134 | `test_ac_m13_m16.py::test_ac_134_importing_again_adds_nothing` | done |  |
| FR-135 | Queue station and receipt output durably alongside the source transaction | AC-135 | `test_ac_m13_m16.py::test_ac_135_failed_print_can_be_recovered` | done | Print queue is recorded; no printer driver is included (INT-03). |
| FR-136 | Retry output without repeating a business event | AC-136 | `test_ac_m13_m16.py::test_ac_136_reprint_makes_no_issue_or_charge` | done |  |

## Security, quality and integration requirements

Items not listed here are covered by the tests above or by the code they name. This section lists what is partial, deferred, or needs a decision.

| Requirement | Status | What is in place | What is missing and why |
|---|---|---|---|
| SEC-01 Tenant boundary | partial | Every authenticated read is limited to the caller's merchant and outlets in `backend/app/core/scope.py`. | PostgreSQL row-level security policies are not installed. They need a separate database role for the application. |
| SEC-04 Station scope | partial | Kitchen roles see preparation data only: no prices, contacts or payments. | Staff are not tied to one station. The SRS data model has no field for it. |
| SEC-07 Service identities | partial | The housekeeping worker runs inside the backend process. | It has no separate restricted database account. |
| SEC-09 Second factor | needs a setting | Enforced for administration when the account has 2FA or the merchant setting is on. | Turn on the merchant setting before go-live. |
| SEC-25 Retention | deferred | Backups are kept for 14 days. | Retention periods by record class need business approval first. |
| SEC-26 Encrypted transport | done | https for every other device, plain http only on the computer itself (`nginx/nginx.conf`, `ops/setup.ps1`, `app/make_certificate.py`). | The certificate is the café's own; each device must trust it once. `nginx/nginx.tls.conf` is for a public domain. |
| NFR-41 Recovery point | done | A checked backup every 10 minutes when data changed, a second copy in `BACKUP_FOLDER`, a warning after one hour without one (`ops/backup.sh`, `test_backups.py`). | The second copy protects against a broken disk only when `BACKUP_FOLDER` is on another disk. |
| NFR-42 Recovery time | partial | `ops/restore.ps1` restored orders, bills and pictures of a 25,730-order system into a separate copy on 2026-12-26; it was working again after 64 seconds. A practice restore runs every day. | The pilot exercise on the outlet's own computer. |
| SEC-30 Restore isolation | done | The daily practice restore runs in a throwaway server without network or application. `MESSAGING_ENABLED=false` for practice copies. |  |
| SEC-27 Secrets | partial | Random secrets in `.env`; the server refuses published ones; the demo password opens nothing; temporary passwords must be replaced (`test_own_passwords.py`). | A regular rotation date and an owner. |
| NFR-18 Schema upgrades | deferred | Migrations run at start. | An upgrade rollback rehearsal. |
| NFR-01 to NFR-08, NFR-16 Performance and availability | deferred | Not measured. | Load tests need the pilot hardware and data volume. |
| NFR-14, NFR-15 Recovery after disconnect | partial | Orders, checks and applied payments are stored on the server and reload on reconnect. | Timed fault drills. |
| NFR-19 to NFR-25 Usability and accessibility | deferred | Status labels are shown as text as well as colour. | Trials with trained staff, a keyboard-only run, and the approved devices. |
| NFR-26 Bilingual printing | partial | Receipts print on 80 mm paper in English and Khmer. | ReportLab 4.2.5 does not shape stacked Khmer letters correctly. Needs a newer ReportLab with a shaping package. |
| NFR-27 Khmer review | deferred | Navigation, forms, reports and buttons are translated. | Some notices and all server error messages are still English. A native reviewer must check the wording. |
| NFR-43 to NFR-45 | deferred | Docker Compose files are supplied. | Install and support drills on the target host. |
| INT-01 Payment provider | partial | Signed webhook, manual verification by reference, uncertain-payment alerts, test mode. | No live KHQR provider is connected. |
| INT-03 Printers and drawers | partial | A print queue with retry; receipts as PDF. | No printer or cash-drawer driver. |
| INT-04 Delivery partner | partial | Orders are accepted, matched, reviewed and settled through the API. | No live partner connection. |
| INT-05 Messaging | partial | Staff alerts by Telegram, webhook, SMS and email, sent once each, with retries and a delivery log (`test_messaging.py`). | No messages to guests yet. They need the consent check for each purpose. |

## How unclear points were read

- **Approvals.** A person cannot approve their own refund, price exception, stock adjustment or purchase order, even with a role that may approve.
- **Out-of-window items.** A menu item outside its serving hours is refused with `SCHEDULE_WINDOW_CLOSED` (422).
- **Points.** Loyalty points are earned on the discounted food value, not on service charges, and partial refunds take back a matching share.
- **Late QR payments.** A QR payment without confirmation after `PENDING_TENDER_MINUTES` becomes `uncertain` and alerts finance; it is never settled automatically.
- **Simultaneous actions.** One open session per table and one live drawer per terminal and currency are enforced by unique indexes (migration `20261225_0002`).
