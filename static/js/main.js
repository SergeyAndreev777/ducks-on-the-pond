"use strict";

const dropZone = document.getElementById("dropZone");
const fileInput = document.getElementById("fileInput");
const fileName = document.getElementById("fileName");
const confidence = document.getElementById("confidence");
const confValue = document.getElementById("confValue");
const processBtn = document.getElementById("processBtn");
const errorBox = document.getElementById("error");
const loader = document.getElementById("loader");
const resultCard = document.getElementById("resultCard");
const resultImage = document.getElementById("resultImage");
const resultVideo = document.getElementById("resultVideo");
const statCount = document.getElementById("statCount");
const statCountLabel = document.getElementById("statCountLabel");
const statTime = document.getElementById("statTime");
const classList = document.getElementById("classList");
const historyBody = document.querySelector("#historyTable tbody");
const historyEmpty = document.getElementById("historyEmpty");

let selectedFile = null;

// --- Выбор файла (клик и drag-and-drop) ------------------------------------

dropZone.addEventListener("click", () => fileInput.click());

fileInput.addEventListener("change", () => {
    if (fileInput.files.length) setFile(fileInput.files[0]);
});

dropZone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));

dropZone.addEventListener("drop", (event) => {
    event.preventDefault();
    dropZone.classList.remove("dragover");
    if (event.dataTransfer.files.length) setFile(event.dataTransfer.files[0]);
});

function setFile(file) {
    selectedFile = file;
    fileName.textContent = `Выбран файл: ${file.name} (${formatSize(file.size)})`;
    processBtn.disabled = false;
    hideError();
}

function formatSize(bytes) {
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
}

confidence.addEventListener("input", () => {
    confValue.textContent = Number(confidence.value).toFixed(2);
});

// --- Обработка --------------------------------------------------------------

processBtn.addEventListener("click", processFile);

async function processFile() {
    if (!selectedFile) return;

    hideError();
    processBtn.disabled = true;
    loader.hidden = false;

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("confidence", confidence.value);

    try {
        const response = await fetch("/process", { method: "POST", body: formData });
        const data = await response.json();
        if (!response.ok) {
            throw new Error(data.error || `Ошибка сервера (${response.status})`);
        }
        showResult(data);
        await loadHistory();
    } catch (err) {
        showError(err.message || "Не удалось обработать файл");
    } finally {
        loader.hidden = true;
        processBtn.disabled = false;
    }
}

function showResult(data) {
    resultCard.hidden = false;

    const isVideo = data.media_type === "video";
    resultImage.hidden = isVideo;
    resultVideo.hidden = !isVideo;
    if (isVideo) {
        resultVideo.src = data.result_url;
        statCountLabel.textContent = "объектов (макс. в кадре)";
    } else {
        resultImage.src = data.result_url;
        statCountLabel.textContent = "объектов обнаружено";
    }

    statCount.textContent = data.count;
    statTime.textContent = data.processing_time.toFixed(2);

    classList.innerHTML = "";
    const classes = Object.entries(data.classes);
    if (!classes.length) {
        const li = document.createElement("li");
        li.textContent = "объекты не найдены";
        classList.appendChild(li);
    }
    for (const [name, count] of classes.sort((a, b) => b[1] - a[1])) {
        const li = document.createElement("li");
        li.textContent = `${name}: ${count}`;
        classList.appendChild(li);
    }

    resultCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

// --- История ----------------------------------------------------------------

async function loadHistory() {
    try {
        const response = await fetch("/history");
        const data = await response.json();
        renderHistory(data.records);
    } catch {
        /* история не критична — не показываем ошибку */
    }
}

function renderHistory(records) {
    historyBody.innerHTML = "";
    historyEmpty.hidden = records.length > 0;

    for (const record of records) {
        const row = document.createElement("tr");
        const cells = [
            record.id,
            record.timestamp.replace("T", " "),
            record.filename,
            record.media_type === "video" ? "видео" : "изображение",
            record.confidence,
            record.processing_time,
            record.objects_count,
        ];
        for (const value of cells) {
            const td = document.createElement("td");
            td.textContent = value;
            row.appendChild(td);
        }
        historyBody.appendChild(row);
    }
}

// --- Ошибки -------------------------------------------------------------------

function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
}

function hideError() {
    errorBox.hidden = true;
}

loadHistory();
