source("../../modules/classification.R")


classification_snapshot <- function() {
  list(
    transactions = list(
      list(transaction_id = "tx-1", source_sheet = "January", source_row = 4,
        description = "Synthetic market", purpose_path = "Household > Food",
        merchant = "Market", tags = list("Essential", "Recurring"),
        assignment_method = "approved_rule", review_status = "owner-approved",
        confidence = 1, rationale = "One approved rule matched", exception_reason = ""),
      list(transaction_id = "tx-2", source_sheet = "February", source_row = 5,
        description = "Synthetic novel", purpose_path = "", merchant = "",
        tags = list(), assignment_method = "model", review_status = "pending",
        confidence = NA, rationale = "Unseen example", exception_reason = "Purpose requires review")
    ),
    taxonomy = list(
      list(label_id = "purpose_house", display_name = "Household", parent_id = NULL, active = TRUE),
      list(label_id = "purpose_food", display_name = "Food", parent_id = "purpose_house", active = TRUE)
    ),
    merchant_aliases = list(
      list(alias_id = "alias-market", merchant_id = "merchant-market", normalized_pattern = "synthetic market", active = TRUE)
    ),
    transaction_labels = list(
      list(transaction_id = "tx-1", dimension = "purpose", label_id = "purpose_food", review_status = "owner-approved")
    )
  )
}


test_that("review rows show purpose merchant and multiple tags", {
  rows <- classification_review_rows(classification_snapshot())
  expect_equal(nrow(rows), 2)
  expect_equal(rows$purpose_path[[1]], "Household > Food")
  expect_equal(rows$merchant[[1]], "Market")
  expect_equal(sort(rows$tags[[1]]), c("Essential", "Recurring"))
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
