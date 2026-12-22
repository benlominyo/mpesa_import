test_that("R app has no workbook write or preview path", {
  sources <- c("../../app.R", list.files("../../modules", full.names = TRUE, pattern = "\\.R$"))
  text <- paste(unlist(lapply(sources, readLines, warn = FALSE)), collapse = "\n")
  for (name in c("apply_preview", "preview_edits", "preview_import", "resolve_import_decisions",
                 "applyChange", "stageEdit", "stageImport", "confirmApply")) {
    expect_false(grepl(name, text, fixed = TRUE), info = name)
  }
})

test_that("app script parses and defines run_finance_app", {
  exprs <- parse("../../app.R")
  defines <- vapply(exprs, function(e) is.call(e) && identical(as.character(e[[1]]), "<-") &&
    identical(as.character(e[[2]]), "run_finance_app"), logical(1))
  expect_true(any(defines))
})
