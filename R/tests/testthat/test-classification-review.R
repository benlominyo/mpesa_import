source("../../modules/classification.R")


classification_snapshot <- function() {
  list(
    transactions = list(
      list(transaction_id = "tx-1", source_sheet = "January", source_row = 4,
        description = "Synthetic market", income = NULL, expenses = 25),
      list(transaction_id = "tx-2", source_sheet = "February", source_row = 5,
        description = "Synthetic novel", income = NULL, expenses = 10)
    ),
    taxonomy = list(
      list(label_id = "purpose_house", dimension = "purpose", display_name = "Household", parent_id = NULL, active = TRUE),
      list(label_id = "purpose_food", dimension = "purpose", display_name = "Food", parent_id = "purpose_house", active = TRUE),
      list(label_id = "purpose_retired", dimension = "purpose", display_name = "Retired", parent_id = NULL, active = FALSE),
      list(label_id = "flow_expense", dimension = "flow", display_name = "Expense", parent_id = NULL, active = TRUE),
      list(label_id = "tag_essential", dimension = "tag", display_name = "Essential", parent_id = NULL, active = TRUE),
      list(label_id = "purpose_other", dimension = "purpose", display_name = "Other", parent_id = "purpose_house", active = TRUE)
    ),
    merchants = list(list(merchant_id = "merchant-market", display_name = "Market", active = TRUE)),
    merchant_aliases = list(
      list(alias_id = "alias-market", merchant_id = "merchant-market", normalized_pattern = "synthetic market", match_type = "exact", active = TRUE)
    ),
    transaction_labels = list(
      list(transaction_id = "tx-1", dimension = "purpose", label_id = "purpose_food", assignment_method = "manual", review_status = "owner-approved"),
      list(transaction_id = "tx-1", dimension = "flow", label_id = "flow_expense", assignment_method = "manual", review_status = "owner-approved"),
      list(transaction_id = "tx-1", dimension = "tag", label_id = "tag_essential", assignment_method = "manual", review_status = "owner-approved")
    )
  )
}


test_that("review rows join approved classifications and expose missing labels", {
  rows <- classification_review_rows(classification_snapshot())
  expect_equal(nrow(rows), 2)
  expect_equal(rows$purpose_path[[1]], "Household > Food")
  expect_equal(rows$suggested_merchant[[1]], "Market")
  expect_equal(rows$flow[[1]], "Expense")
  expect_equal(rows$tags[[1]], "Essential")
  expect_equal(rows$source_sheet[[1]], "January")
  expect_equal(rows$source_row[[1]], 4L)
  expect_equal(rows$purpose_path[[2]], "Unassigned")
  expect_true(rows$pending[[2]])
  expect_match(rows$exception_reason[[2]], "Purpose")
})


test_that("classification controls expose only active choices with Purpose leaves", {
  choices <- classification_review_choices(classification_snapshot())
  expect_named(choices, c("purpose", "flow", "tag", "merchant"))
  expect_named(choices$purpose, c("Household > Food", "Household > Other"))
  expect_equal(unname(choices$purpose[["Household > Food"]]), "purpose_food")
  expect_false("Purpose" %in% names(choices$purpose))
  expect_false("Retired" %in% names(choices$purpose))
  expect_named(choices$flow, "Expense")
  expect_equal(unname(choices$flow[["Expense"]]), "flow_expense")
  expect_named(choices$tag, "Essential")
  expect_named(choices$merchant, "Market")
  expect_equal(unname(choices$merchant[["Market"]]), "merchant-market")
  html <- as.character(shiny::selectInput("purpose-choice-test", "Purpose", choices$purpose))
  expect_true(grepl('value="purpose_food" selected>Household &gt; Food', html, fixed = TRUE))
})


test_that("optional import selector values normalize blank UI selections to NULL", {
  expect_null(classification_optional_id(""))
  expect_null(classification_optional_id("  "))
  expect_null(classification_optional_id(NULL))
  expect_equal(classification_optional_id("flow_expense"), "flow_expense")
  expect_equal(classification_optional_ids(c("tag_essential", "", NA_character_)), "tag_essential")
})


test_that("ambiguous merchant aliases remain visibly unassigned", {
  snapshot <- classification_snapshot()
  snapshot$merchant_aliases <- c(snapshot$merchant_aliases, list(
    list(alias_id = "alias-market-prefix", merchant_id = "merchant-market",
      normalized_pattern = "synthetic", match_type = "prefix", active = TRUE)
  ))
  rows <- classification_review_rows(snapshot)
  expect_equal(rows$suggested_merchant[[1]], "Unassigned")
  expect_match(rows$exception_reason[[1]], "Ambiguous merchant")
})


test_that("unresolved new import blocks apply", {
  preview <- list(
    row_proposals = list(
      list(after = list(Transaction = "Synthetic novel"), classification = list(review_status = "pending", purpose_leaf_id = NULL))
    )
  )
  expect_false(classification_review_complete(preview))
})


test_that("every import row needs an active owner-approved Purpose and explicit duplicate decision", {
  proposal <- function(id, purpose = "purpose_food", status = "owner-approved", duplicate = FALSE) {
    list(after = list(`Transaction ID` = id), duplicate_candidate = duplicate,
      classification = list(purpose_leaf_id = purpose, review_status = status))
  }
  ordinary <- list(row_proposals = list(proposal("tx-1")), duplicate_candidates = list(),
    active_purpose_leaf_ids = "purpose_food")
  expect_true(classification_review_complete(ordinary))

  inactive <- ordinary
  inactive$row_proposals[[1]]$classification$purpose_leaf_id <- "purpose_retired"
  expect_false(classification_review_complete(inactive))

  unresolved <- list(row_proposals = list(proposal("tx-1", duplicate = TRUE)),
    duplicate_candidates = list(list(proposal_index = 0L, decision = NULL)),
    active_purpose_leaf_ids = "purpose_food")
  expect_false(classification_review_complete(unresolved))

  skipped <- unresolved
  skipped$duplicate_candidates[[1]]$decision <- "skip"
  expect_true(classification_review_complete(skipped))
})


synthetic_review_snapshot <- function(rows, aliases) {
  taxonomy <- list(list(label_id = "purpose_food", dimension = "purpose", display_name = "Food",
    parent_id = NULL, active = TRUE))
  transactions <- lapply(seq_len(rows), function(index) list(
    transaction_id = paste0("tx-", index), source_sheet = "January", source_row = index + 4L,
    date = "2026-01-05", description = paste("synthetic shop", index), period = "2026-01",
    category = "Food", income = NA_real_, expenses = 10, balance = NA_real_))
  merchants <- lapply(seq_len(aliases), function(index) list(
    merchant_id = paste0("m", index), display_name = paste("Merchant", index), active = TRUE))
  merchant_aliases <- lapply(seq_len(aliases), function(index) list(
    alias_id = paste0("a", index), merchant_id = paste0("m", index),
    normalized_pattern = paste("synthetic shop", index + 1000L), match_type = "exact", active = TRUE))
  list(transactions = transactions, taxonomy_nodes = taxonomy, merchants = merchants,
    merchant_aliases = merchant_aliases, transaction_labels = list())
}

test_that("400 rows with 200 aliases build in under 6 seconds", {
  snapshot <- synthetic_review_snapshot(400, 200)
  elapsed <- system.time(rows <- classification_review_rows(snapshot))[["elapsed"]]
  expect_equal(nrow(rows), 400)
  expect_lt(elapsed, 6)  # regression bound: the old per-row normalization took ~14 s
})

test_that("merchant column is labelled as a suggestion and drops always-empty columns", {
  rows <- classification_review_rows(synthetic_review_snapshot(3, 2))
  expect_true("suggested_merchant" %in% names(rows))
  expect_false("merchant" %in% names(rows))
  expect_false(any(c("confidence", "rationale") %in% names(rows)))
})
