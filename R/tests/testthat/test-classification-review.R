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
  expect_equal(rows$merchant[[1]], "Market")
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
  expect_equal(rows$merchant[[1]], "Unassigned")
  expect_match(rows$exception_reason[[1]], "Ambiguous merchant")
})


test_that("tree filter keeps parent context", {
  filtered <- filter_classification_tree(classification_snapshot()$taxonomy, "purpose_food")
  expect_true(any(filtered$label_id == "purpose_house"))
  expect_true(any(filtered$label_id == "purpose_food"))
})


test_that("group acceptance refuses mixed legacy evidence", {
  labels <- list(
    list(normalized_key = "synthetic_shop", legacy_label_counts = list(Food = 1, Transport = 1), needs_row_review = TRUE)
  )
  decision <- resolve_group_acceptance(labels, accepted = TRUE)
  expect_false(decision$accepted)
  expect_equal(decision$reason, "Mixed legacy evidence requires row review")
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


test_that("R bridge returns plain values not Python objects", {
  snapshot <- plain_python_snapshot(list(
    taxonomy = list(list(label_id = "purpose_food", display_name = "Food", parent_id = NULL, active = TRUE)),
    merchant_aliases = list(),
    transaction_labels = list()
  ))
  expect_true(is.list(snapshot))
  expect_true(is.character(snapshot$taxonomy[[1]]$label_id))
  expect_true(is.logical(snapshot$taxonomy[[1]]$active))
})
