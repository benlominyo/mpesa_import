import "../../src/styles.css";
import { apiClient } from "../../src/api/client";
import { createClassificationForm } from "../../src/features/review/classification_form";

const taxonomy = await apiClient.taxonomy();
const show = () => (output.textContent = JSON.stringify(form.values()));
const form = createClassificationForm(() => taxonomy, { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null }, show);
const output = document.createElement("output");
output.id = "values";
show();
document.getElementById("harness")!.append(form.element, output);
