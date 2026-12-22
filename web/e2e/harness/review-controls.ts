import "../../src/styles.css";
import { apiClient } from "../../src/api/client";
import { createClassificationForm } from "../../src/features/review/classification_form";

const taxonomy = await apiClient.taxonomy();
const form = createClassificationForm(taxonomy, { purposeLeafId: null, flowId: null, tagIds: [], merchantId: null, duplicate: null });
const output = document.createElement("output");
output.id = "values";
const show = () => (output.textContent = JSON.stringify(form.values()));
form.element.addEventListener("change", show);
show();
document.getElementById("harness")!.append(form.element, output);
