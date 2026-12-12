(function () {
  "use strict";

  const SAMPLES = {
    demo: [
      "ACME Supplies",
      "Invoice #: INV-2041",
      "Date: 2026-11-18",
      "Currency: USD",
      "",
      "Widgets x 4 = 40.00",
      "Cables x 2 = 15.00",
      "",
      "Tax: 5.00",
      "Total: 62.00"
    ].join("\n"),
    clean: [
      "Northwind Advisory LLC",
      "Invoice Number: NW-2026-088",
      "Date: Nov 12, 2026",
      "Currency: USD",
      "",
      "Architecture Review (6 hrs @ 150.00): 900.00",
      "Security Audit Report (1 @ 450.00): 450.00",
      "",
      "Subtotal: 1350.00",
      "Discount: 100.00",
      "Tax: 100.00",
      "Total: 1350.00"
    ].join("\n"),
    tax_included: [
      "Bistro Lumiere",
      "Receipt #: BL-4419",
      "Date: 18.11.2026",
      "Currency: EUR",
      "",
      "1x Tasting Menu @ 65.00 = 65.00",
      "2x Espresso @ 10.00 = 20.00",
      "",
      "Subtotal (VAT included): 85.00",
      "Included VAT (20%): 14.17",
      "Total Paid: 85.00"
    ].join("\n"),
    credit_note: [
      "Apex Hardware Co.",
      "Credit Note: CN-9012",
      "Date: 2026-10-05",
      "Currency: USD",
      "",
      "Returned Server Rack Shelf x 2 @ -60.00 = -120.00",
      "",
      "Subtotal: -120.00",
      "Tax: -12.00",
      "Total Credit: -132.00"
    ].join("\n")
  };

  const INVOICE_FIELDS = [
    "vendor",
    "invoice_number",
    "date_raw",
    "date",
    "currency",
    "subtotal",
    "discount",
    "tax",
    "other_charges",
    "total"
  ];

  const NUMERIC_FIELDS = new Set([
    "subtotal",
    "discount",
    "tax",
    "other_charges",
    "total"
  ]);

  const state = {
    selectedFile: null,
    objectUrl: null,
    activeInputMode: null, // "file" | "text"
    invoice: null,
    validation: null,
    source: null,
    isEditing: false,
    showPdfText: false,
    validateTimer: null,
    isExtracting: false
  };

  // Elements
  const inputScreen = document.getElementById("input-screen");
  const landingSections = document.getElementById("landing-sections");
  const reviewScreen = document.getElementById("review-screen");
  const btnNewInvoice = document.getElementById("btn-new-invoice");
  const navLinks = document.querySelectorAll("[data-nav-target]");
  const topNavLinks = document.querySelectorAll(".topbar-nav .nav-link");

  const dropZone = document.getElementById("drop-zone");
  const fileInput = document.getElementById("file-input");
  const btnBrowseFile = document.getElementById("btn-browse-file");
  const btnClearFile = document.getElementById("btn-clear-file");
  const dropZoneEmpty = document.getElementById("drop-zone-empty");
  const dropZoneSelected = document.getElementById("drop-zone-selected");
  const selectedFileName = document.getElementById("selected-file-name");
  const selectedFileMeta = document.getElementById("selected-file-meta");

  const sampleFileSelect = document.getElementById("sample-file-select");
  const btnLoadSampleFile = document.getElementById("btn-load-sample-file");
  const sampleFileError = document.getElementById("sample-file-error");

  const pasteInput = document.getElementById("paste-input");
  const sampleButtons = document.querySelectorAll("[data-sample]");

  const btnExtract = document.getElementById("btn-extract");
  const extractSpinner = document.getElementById("extract-spinner");
  const extractBtnLabel = document.getElementById("extract-btn-label");

  const inputErrorBanner = document.getElementById("input-error-banner");
  const inputErrorText = document.getElementById("input-error-text");

  const reviewSourceMeta = document.getElementById("review-source-meta");
  const reviewErrorBanner = document.getElementById("review-error-banner");
  const reviewErrorText = document.getElementById("review-error-text");

  const btnEditFields = document.getElementById("btn-edit-fields");
  const btnExportCsv = document.getElementById("btn-export-csv");
  const btnTogglePdfText = document.getElementById("btn-toggle-pdf-text");
  const originalViewer = document.getElementById("original-viewer");

  const validationBanner = document.getElementById("validation-banner");
  const statusChip = document.getElementById("status-chip");
  const confidenceText = document.getElementById("confidence-text");
  const syncIndicator = document.getElementById("sync-indicator");
  const mismatchReason = document.getElementById("mismatch-reason");
  const flagsList = document.getElementById("flags-list");

  const editModeHint = document.getElementById("edit-mode-hint");
  const btnAddLine = document.getElementById("btn-add-line");
  const thLineActions = document.getElementById("th-line-actions");
  const lineItemsTbody = document.getElementById("line-items-tbody");
  const noLineItems = document.getElementById("no-line-items");

  const exportModal = document.getElementById("export-modal");
  const modalDescription = document.getElementById("modal-description");
  const btnModalCancel = document.getElementById("btn-modal-cancel");
  const btnModalConfirm = document.getElementById("btn-modal-confirm");

  function clearChildren(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function showError(banner, textEl, message) {
    textEl.textContent = message;
    banner.classList.remove("hidden");
  }

  function hideError(banner, textEl) {
    textEl.textContent = "";
    banner.classList.add("hidden");
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return bytes + " B";
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function formatDisplayValue(field, val) {
    if (val === null || val === undefined || val === "") {
      return "null";
    }
    if (NUMERIC_FIELDS.has(field)) {
      const num = Number(val);
      if (Number.isFinite(num)) {
        return num.toFixed(2);
      }
    }
    return String(val);
  }

  function formatLineNum(val, decimals) {
    if (val === null || val === undefined || val === "") {
      return "";
    }
    const num = Number(val);
    if (!Number.isFinite(num)) return String(val);
    if (decimals === 2) return num.toFixed(2);
    return Number.isInteger(num) ? String(num) : String(num);
  }

  function revokeObjectUrl() {
    if (state.objectUrl) {
      URL.revokeObjectURL(state.objectUrl);
      state.objectUrl = null;
    }
  }

  function setSelectedFile(file) {
    hideError(inputErrorBanner, inputErrorText);
    if (sampleFileError) {
      sampleFileError.textContent = "";
      sampleFileError.classList.add("hidden");
    }
    revokeObjectUrl();
    state.selectedFile = file || null;
    if (file) {
      state.activeInputMode = "file";
      state.objectUrl = URL.createObjectURL(file);
      selectedFileName.textContent = file.name;
      selectedFileMeta.textContent = formatBytes(file.size) + (file.type ? " · " + file.type : "");
      dropZoneEmpty.classList.add("hidden");
      dropZoneSelected.classList.remove("hidden");
      clearSampleHighlight();
    } else {
      dropZoneSelected.classList.add("hidden");
      dropZoneEmpty.classList.remove("hidden");
      selectedFileName.textContent = "";
      selectedFileMeta.textContent = "";
      if (pasteInput.value.trim()) {
        state.activeInputMode = "text";
      } else {
        state.activeInputMode = null;
      }
    }
  }

  function clearSampleHighlight() {
    sampleButtons.forEach(function (btn) {
      btn.classList.remove("active");
    });
  }

  function setLoading(loading) {
    state.isExtracting = loading;
    btnExtract.disabled = loading;
    if (loading) {
      extractSpinner.classList.remove("hidden");
      extractBtnLabel.textContent = "Extracting...";
    } else {
      extractSpinner.classList.add("hidden");
      extractBtnLabel.textContent = "Extract data";
    }
  }

  // Drag & Drop handlers
  dropZone.addEventListener("click", function (e) {
    if (e.target === btnClearFile) return;
    fileInput.click();
  });

  dropZone.addEventListener("keydown", function (e) {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });

  btnBrowseFile.addEventListener("click", function (e) {
    e.stopPropagation();
    fileInput.click();
  });

  btnClearFile.addEventListener("click", function (e) {
    e.stopPropagation();
    fileInput.value = "";
    setSelectedFile(null);
  });

  fileInput.addEventListener("change", function () {
    hideError(inputErrorBanner, inputErrorText);
    const file = fileInput.files && fileInput.files[0] ? fileInput.files[0] : null;
    setSelectedFile(file);
  });

  dropZone.addEventListener("dragover", function (e) {
    e.preventDefault();
    dropZone.classList.add("drag-over");
  });

  dropZone.addEventListener("dragleave", function () {
    dropZone.classList.remove("drag-over");
  });

  dropZone.addEventListener("drop", function (e) {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
    hideError(inputErrorBanner, inputErrorText);
    const files = e.dataTransfer && e.dataTransfer.files;
    if (files && files.length > 0) {
      setSelectedFile(files[0]);
    }
  });

  // Sample buttons & paste box
  sampleButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      hideError(inputErrorBanner, inputErrorText);
      const key = btn.getAttribute("data-sample");
      if (!key || !SAMPLES[key]) return;
      fileInput.value = "";
      setSelectedFile(null);
      pasteInput.value = SAMPLES[key];
      state.activeInputMode = "text";
      clearSampleHighlight();
      btn.classList.add("active");
    });
  });

  pasteInput.addEventListener("input", function () {
    hideError(inputErrorBanner, inputErrorText);
    clearSampleHighlight();
    if (pasteInput.value.trim()) {
      fileInput.value = "";
      setSelectedFile(null);
      state.activeInputMode = "text";
    } else if (!state.selectedFile) {
      state.activeInputMode = null;
    }
  });

  // Extract
  btnExtract.addEventListener("click", async function () {
    if (state.isExtracting) return;
    hideError(inputErrorBanner, inputErrorText);

    const formData = new FormData();
    const textVal = pasteInput.value.trim();

    if (state.activeInputMode === "file" && state.selectedFile) {
      formData.append("file", state.selectedFile);
    } else if (state.activeInputMode === "text" && textVal) {
      formData.append("text", textVal);
    } else if (state.selectedFile) {
      formData.append("file", state.selectedFile);
    } else if (textVal) {
      formData.append("text", textVal);
    } else {
      showError(inputErrorBanner, inputErrorText, "Please upload a PDF, PNG, or JPG file, or paste invoice text.");
      return;
    }

    setLoading(true);
    try {
      const resp = await fetch("/api/extract", {
        method: "POST",
        body: formData
      });
      const data = await resp.json().catch(function () {
        return {};
      });
      if (!resp.ok) {
        const msg = data.detail || "Extraction failed (HTTP " + resp.status + ").";
        showError(inputErrorBanner, inputErrorText, msg);
        return;
      }

      state.invoice = data.invoice;
      state.validation = data.validation;
      state.source = data.source;
      state.isEditing = false;
      state.showPdfText = false;

      renderReviewScreen();
      inputScreen.classList.add("hidden");
      if (landingSections) {
        landingSections.classList.add("hidden");
      }
      reviewScreen.classList.remove("hidden");
      btnNewInvoice.classList.remove("hidden");
      window.scrollTo({ top: 0, behavior: "auto" });
    } catch (err) {
      showError(inputErrorBanner, inputErrorText, "Network error while contacting the server.");
    } finally {
      setLoading(false);
    }
  });

  function setActiveTopNav(targetId) {
    topNavLinks.forEach(function (link) {
      if (link.getAttribute("data-nav-target") === targetId) {
        link.classList.add("active");
      } else {
        link.classList.remove("active");
      }
    });
  }

  function resetToInputScreen() {
    if (state.validateTimer) {
      clearTimeout(state.validateTimer);
      state.validateTimer = null;
    }
    state.invoice = null;
    state.validation = null;
    state.source = null;
    state.isEditing = false;
    state.showPdfText = false;
    clearChildren(originalViewer);
    hideError(reviewErrorBanner, reviewErrorText);
    hideError(inputErrorBanner, inputErrorText);
    reviewScreen.classList.add("hidden");
    btnNewInvoice.classList.add("hidden");
    inputScreen.classList.remove("hidden");
    if (landingSections) {
      landingSections.classList.remove("hidden");
    }
  }

  // New Invoice / Reset
  btnNewInvoice.addEventListener("click", function () {
    resetToInputScreen();
    setActiveTopNav(null);
    window.scrollTo({ top: 0, behavior: "auto" });
  });

  // Top & footer section navigation
  navLinks.forEach(function (link) {
    link.addEventListener("click", function (e) {
      const targetId = link.getAttribute("data-nav-target");
      if (!targetId) return;
      if (!reviewScreen.classList.contains("hidden")) {
        resetToInputScreen();
      }
      setActiveTopNav(targetId);
      const targetEl = document.getElementById(targetId);
      if (targetEl) {
        e.preventDefault();
        targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });

  // Render Review Screen
  function renderReviewScreen() {
    renderOriginalViewer();
    renderValidationBanner();
    renderFields();
    renderLineItems();
    updateEditControls();
  }

  function renderOriginalViewer() {
    clearChildren(originalViewer);
    const src = state.source || { kind: "text" };
    const kindLabels = {
      text: "Source: Pasted Text",
      digital_pdf: "Source: Digital PDF (" + (src.page_count || 1) + " page" + (src.page_count === 1 ? "" : "s") + ", parsed locally)",
      scanned_pdf: "Source: Scanned PDF (" + (src.page_count || 1) + " page" + (src.page_count === 1 ? "" : "s") + ")",
      image: "Source: Uploaded Image (metadata stripped)"
    };
    reviewSourceMeta.textContent = kindLabels[src.kind] || "Source document";

    if (src.kind === "digital_pdf" && src.extracted_text) {
      btnTogglePdfText.classList.remove("hidden");
      btnTogglePdfText.textContent = state.showPdfText ? "View PDF preview" : "View extracted text";
    } else {
      btnTogglePdfText.classList.add("hidden");
    }

    if (src.kind === "text" || (src.kind === "digital_pdf" && state.showPdfText)) {
      const pre = document.createElement("pre");
      pre.className = "original-text-pre";
      pre.textContent = src.extracted_text || pasteInput.value.trim() || "";
      originalViewer.appendChild(pre);
      return;
    }

    if (src.kind === "image" && state.objectUrl) {
      const img = document.createElement("img");
      img.className = "original-image";
      img.src = state.objectUrl;
      img.alt = "Uploaded invoice preview";
      originalViewer.appendChild(img);
      return;
    }

    if ((src.kind === "digital_pdf" || src.kind === "scanned_pdf") && state.objectUrl) {
      const frame = document.createElement("iframe");
      frame.className = "original-pdf-frame";
      frame.src = state.objectUrl;
      frame.title = "Uploaded PDF preview";
      originalViewer.appendChild(frame);
      return;
    }

    const fallback = document.createElement("pre");
    fallback.className = "original-text-pre";
    fallback.textContent = src.extracted_text || "Original document preview unavailable.";
    originalViewer.appendChild(fallback);
  }

  btnTogglePdfText.addEventListener("click", function () {
    state.showPdfText = !state.showPdfText;
    renderOriginalViewer();
  });

  function renderValidationBanner() {
    const val = state.validation;
    if (!val) return;

    validationBanner.classList.remove("state-error", "state-warning", "state-valid");
    statusChip.classList.remove("chip-error", "chip-warning", "chip-success");

    const hasError = val.flags.some(function (f) {
      return f.severity === "error";
    });
    const hasWarning = val.flags.some(function (f) {
      return f.severity === "warning";
    });

    if (hasError) {
      validationBanner.classList.add("state-error");
      statusChip.classList.add("chip-error");
      statusChip.textContent = "Errors Detected · Needs Review";
    } else if (hasWarning || val.needs_review) {
      validationBanner.classList.add("state-warning");
      statusChip.classList.add("chip-warning");
      statusChip.textContent = "Warnings · Needs Review";
    } else {
      validationBanner.classList.add("state-valid");
      statusChip.classList.add("chip-success");
      statusChip.textContent = "Verified · Ready to Export";
    }

    const pct = Math.round((val.confidence_score || 0) * 100);
    confidenceText.textContent = "Confidence: " + pct + "%";

    if (val.mismatch_reason) {
      mismatchReason.textContent = val.mismatch_reason;
      mismatchReason.classList.remove("hidden");
    } else {
      mismatchReason.textContent = "";
      mismatchReason.classList.add("hidden");
    }

    clearChildren(flagsList);
    if (val.flags.length === 0) {
      const li = document.createElement("li");
      li.className = "flag-item";
      li.textContent = "All required fields and arithmetic checks passed within 0.02 tolerance.";
      flagsList.appendChild(li);
    } else {
      val.flags.forEach(function (flag) {
        const li = document.createElement("li");
        li.className = "flag-item";

        const badge = document.createElement("span");
        badge.className = "flag-severity " + (flag.severity === "error" ? "sev-error" : "sev-warning");
        badge.textContent = flag.severity;

        const msg = document.createElement("span");
        msg.textContent = flag.message;

        li.appendChild(badge);
        li.appendChild(msg);
        flagsList.appendChild(li);
      });
    }
  }

  function renderFields() {
    const inv = state.invoice || {};
    INVOICE_FIELDS.forEach(function (field) {
      const viewEl = document.getElementById("view-" + field);
      const inputEl = document.getElementById("field-" + field);
      const val = inv[field];

      if (val === null || val === undefined || val === "") {
        viewEl.textContent = "—";
        viewEl.classList.add("is-null");
      } else {
        viewEl.textContent = formatDisplayValue(field, val);
        viewEl.classList.remove("is-null");
      }

      if (inputEl) {
        inputEl.value = val === null || val === undefined ? "" : String(val);
      }

      if (state.isEditing) {
        viewEl.classList.add("hidden");
        inputEl.classList.remove("hidden");
      } else {
        inputEl.classList.add("hidden");
        viewEl.classList.remove("hidden");
      }
    });
  }

  function renderLineItems() {
    const items = (state.invoice && state.invoice.line_items) || [];
    clearChildren(lineItemsTbody);

    if (items.length === 0) {
      noLineItems.classList.remove("hidden");
    } else {
      noLineItems.classList.add("hidden");
    }

    items.forEach(function (item, idx) {
      const tr = document.createElement("tr");

      const tdIdx = document.createElement("td");
      tdIdx.className = "col-num";
      tdIdx.textContent = String(idx + 1);
      tr.appendChild(tdIdx);

      // Description
      const tdDesc = document.createElement("td");
      if (state.isEditing) {
        const inp = document.createElement("input");
        inp.type = "text";
        inp.className = "table-input";
        inp.value = item.description == null ? "" : String(item.description);
        inp.setAttribute("aria-label", "Line " + (idx + 1) + " description");
        inp.addEventListener("input", function () {
          state.invoice.line_items[idx].description = inp.value.trim() === "" ? null : inp.value;
          scheduleRevalidate();
        });
        tdDesc.appendChild(inp);
      } else {
        tdDesc.textContent = item.description == null ? "—" : String(item.description);
      }
      tr.appendChild(tdDesc);

      // Quantity, Unit Price, Amount
      [
        { key: "quantity", decimals: 0, label: "quantity" },
        { key: "unit_price", decimals: 2, label: "unit price" },
        { key: "amount", decimals: 2, label: "amount" }
      ].forEach(function (col) {
        const td = document.createElement("td");
        td.className = "num-col";
        if (state.isEditing) {
          const inp = document.createElement("input");
          inp.type = "number";
          inp.step = "any";
          inp.className = "table-input num-input";
          inp.value = item[col.key] == null ? "" : String(item[col.key]);
          inp.setAttribute("aria-label", "Line " + (idx + 1) + " " + col.label);
          inp.addEventListener("input", function () {
            const raw = inp.value.trim();
            state.invoice.line_items[idx][col.key] = raw === "" ? null : Number(raw);
            scheduleRevalidate();
          });
          td.appendChild(inp);
        } else {
          const formatted = formatLineNum(item[col.key], col.decimals);
          td.textContent = formatted === "" ? "—" : formatted;
        }
        tr.appendChild(td);
      });

      // Remove button in edit mode
      if (state.isEditing) {
        const tdAct = document.createElement("td");
        tdAct.className = "col-actions";
        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "btn btn-ghost btn-sm";
        removeBtn.textContent = "Remove";
        removeBtn.addEventListener("click", function () {
          state.invoice.line_items.splice(idx, 1);
          renderLineItems();
          scheduleRevalidate(0);
        });
        tdAct.appendChild(removeBtn);
        tr.appendChild(tdAct);
      }

      lineItemsTbody.appendChild(tr);
    });
  }

  function updateEditControls() {
    btnEditFields.textContent = state.isEditing ? "Done Editing" : "Edit Fields";
    if (state.isEditing) {
      editModeHint.classList.remove("hidden");
      btnAddLine.classList.remove("hidden");
      thLineActions.classList.remove("hidden");
    } else {
      editModeHint.classList.add("hidden");
      btnAddLine.classList.add("hidden");
      thLineActions.classList.add("hidden");
    }
  }

  // Edit Fields toggle
  btnEditFields.addEventListener("click", function () {
    state.isEditing = !state.isEditing;
    updateEditControls();
    renderFields();
    renderLineItems();
  });

  // Add line item
  btnAddLine.addEventListener("click", function () {
    if (!state.invoice) return;
    state.invoice.line_items.push({
      description: null,
      quantity: null,
      unit_price: null,
      amount: null
    });
    renderLineItems();
    scheduleRevalidate(0);
  });

  // Input listeners for invoice fields
  INVOICE_FIELDS.forEach(function (field) {
    const inputEl = document.getElementById("field-" + field);
    if (!inputEl) return;
    inputEl.addEventListener("input", function () {
      if (!state.invoice) return;
      const raw = inputEl.value.trim();
      if (NUMERIC_FIELDS.has(field)) {
        state.invoice[field] = raw === "" ? null : Number(raw);
      } else if (field === "currency") {
        state.invoice[field] = raw === "" ? null : raw.toUpperCase();
      } else {
        state.invoice[field] = raw === "" ? null : raw;
      }

      // If user edits date_raw, clear derived date so server re-parses it
      if (field === "date_raw") {
        state.invoice.date = null;
      }
      scheduleRevalidate();
    });
  });

  function scheduleRevalidate(delayMs) {
    const wait = typeof delayMs === "number" ? delayMs : 250;
    if (state.validateTimer) {
      clearTimeout(state.validateTimer);
    }
    syncIndicator.classList.remove("hidden");
    state.validateTimer = setTimeout(runServerValidation, wait);
  }

  async function runServerValidation() {
    if (!state.invoice) return;
    hideError(reviewErrorBanner, reviewErrorText);
    try {
      const resp = await fetch("/api/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.invoice)
      });
      const data = await resp.json().catch(function () {
        return {};
      });
      if (!resp.ok) {
        showError(reviewErrorBanner, reviewErrorText, data.detail || "Validation failed.");
        return;
      }

      // Keep active focus safe while updating normalized date and validation status
      const activeId = document.activeElement ? document.activeElement.id : null;
      state.invoice.date = data.invoice.date;
      state.invoice.currency = data.invoice.currency;
      state.validation = data.validation;

      // Update read-only date field value if user wasn't typing directly in #field-date
      const dateInput = document.getElementById("field-date");
      if (dateInput && activeId !== "field-date") {
        dateInput.value = state.invoice.date == null ? "" : state.invoice.date;
      }
      const dateView = document.getElementById("view-date");
      if (dateView) {
        dateView.textContent = state.invoice.date == null ? "—" : state.invoice.date;
        dateView.classList.toggle("is-null", state.invoice.date == null);
      }

      renderValidationBanner();
    } catch (err) {
      showError(reviewErrorBanner, reviewErrorText, "Could not reach server for live revalidation.");
    } finally {
      syncIndicator.classList.add("hidden");
    }
  }

  // Export CSV + Confirmation modal when flags remain
  btnExportCsv.addEventListener("click", async function () {
    if (!state.invoice) return;
    hideError(reviewErrorBanner, reviewErrorText);

    // Ensure latest edits are validated before deciding confirmation
    if (state.validateTimer) {
      clearTimeout(state.validateTimer);
      state.validateTimer = null;
      await runServerValidation();
    }

    const remainingFlags = (state.validation && state.validation.flags) || [];
    if (remainingFlags.length > 0) {
      modalDescription.textContent =
        "This invoice still has " +
        remainingFlags.length +
        " unresolved validation flag" +
        (remainingFlags.length === 1 ? "" : "s") +
        ". You can go back to edit fields or export the CSV with the flags included.";
      exportModal.classList.remove("hidden");
      btnModalCancel.focus();
      return;
    }

    await performCsvDownload();
  });

  btnModalCancel.addEventListener("click", function () {
    exportModal.classList.add("hidden");
  });

  btnModalConfirm.addEventListener("click", async function () {
    exportModal.classList.add("hidden");
    await performCsvDownload();
  });

  exportModal.addEventListener("click", function (e) {
    if (e.target === exportModal) {
      exportModal.classList.add("hidden");
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !exportModal.classList.contains("hidden")) {
      exportModal.classList.add("hidden");
    }
  });

  async function performCsvDownload() {
    if (!state.invoice) return;
    try {
      const resp = await fetch("/api/export", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.invoice)
      });
      if (!resp.ok) {
        const data = await resp.json().catch(function () {
          return {};
        });
        showError(reviewErrorBanner, reviewErrorText, data.detail || "CSV export failed.");
        return;
      }

      const blob = await resp.blob();
      const disposition = resp.headers.get("Content-Disposition") || "";
      const match = /filename="?([^";]+)"?/i.exec(disposition);
      const filename = match ? match[1] : "invoice-export.csv";

      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      showError(reviewErrorBanner, reviewErrorText, "Network error while exporting CSV.");
    }
  }

  function showSampleFileError(msg) {
    if (!sampleFileError) return;
    sampleFileError.textContent = msg;
    sampleFileError.classList.remove("hidden");
  }

  function clearSampleFileError() {
    if (!sampleFileError) return;
    sampleFileError.textContent = "";
    sampleFileError.classList.add("hidden");
  }

  function inferMimeFromFilename(name) {
    const lower = (name || "").toLowerCase();
    if (lower.endsWith(".pdf")) return "application/pdf";
    if (lower.endsWith(".png")) return "image/png";
    if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
    if (lower.endsWith(".txt")) return "text/plain";
    return "application/octet-stream";
  }

  async function initSampleFiles() {
    if (!sampleFileSelect) return;
    try {
      const resp = await fetch("/api/samples");
      if (!resp.ok) return;
      const data = await resp.json();
      const samples = (data && data.samples) || [];
      clearChildren(sampleFileSelect);

      const ordered = samples.slice().sort(function (a, b) {
        const aTxt = a.format === "txt" ? 1 : 0;
        const bTxt = b.format === "txt" ? 1 : 0;
        if (aTxt !== bTxt) return aTxt - bTxt;
        return a.filename.localeCompare(b.filename);
      });

      ordered.forEach(function (item) {
        const opt = document.createElement("option");
        opt.value = item.filename;
        opt.textContent = item.label;
        sampleFileSelect.appendChild(opt);
      });
    } catch (err) {
      // Non-fatal if samples list fails
    }
  }

  if (sampleFileSelect) {
    sampleFileSelect.addEventListener("change", function () {
      clearSampleFileError();
    });
  }

  if (btnLoadSampleFile) {
    btnLoadSampleFile.addEventListener("click", async function () {
      const filename = sampleFileSelect ? sampleFileSelect.value : "";
      if (!filename) return;
      hideError(inputErrorBanner, inputErrorText);
      clearSampleFileError();
      try {
        const resp = await fetch("/api/samples/" + encodeURIComponent(filename));
        if (!resp.ok) {
          showSampleFileError("Could not load sample file (HTTP " + resp.status + ").");
          return;
        }
        const contentType = (resp.headers.get("Content-Type") || "").toLowerCase();
        if (contentType.indexOf("text/html") !== -1) {
          showSampleFileError("Sample fetch was intercepted by an HTML response. Please reload and retry.");
          return;
        }
        const blob = await resp.blob();
        if (filename.endsWith(".txt")) {
          const text = await blob.text();
          fileInput.value = "";
          setSelectedFile(null);
          pasteInput.value = text;
          state.activeInputMode = "text";
        } else {
          const mimeType = inferMimeFromFilename(filename);
          const file = new File([blob], filename, { type: mimeType });
          setSelectedFile(file);
        }
      } catch (err) {
        showSampleFileError("Network error while loading sample file.");
      }
    });
  }

  initSampleFiles();
})();
