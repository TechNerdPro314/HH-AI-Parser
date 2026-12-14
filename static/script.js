const resumeEl = document.getElementById("resume");
const queryEl = document.getElementById("query");
const areaEl = document.getElementById("area");
const experienceEl = document.getElementById("experience");
const scheduleEl = document.getElementById("schedule");
const searchBtn = document.getElementById("searchBtn");
const statusEl = document.getElementById("status");
const resultsCard = document.getElementById("resultsCard");
const vacanciesEl = document.getElementById("vacancies");
const letterCard = document.getElementById("letterCard");
const letterMeta = document.getElementById("letterMeta");
const letterText = document.getElementById("letterText");
const copyBtn = document.getElementById("copyBtn");

const API = "http://localhost:8000";

function setStatus(text, isError = false) {
    statusEl.textContent = text;
    statusEl.className = "status" + (isError ? " error" : "");
}

/**
 * Аккуратно превращает неуспешный ответ в Error с человекочитаемым текстом.
 * Учитывает 422 (валидация), 429 (rate limit), 5xx (внешние сервисы).
 */
async function buildError(resp) {
    if (resp.status === 429) {
        const retryAfter = resp.headers.get("Retry-After") || "60";
        return new Error(`Слишком много запросов. Попробуйте через ${retryAfter} сек.`);
    }
    try {
        const data = await resp.json();
        if (data && data.detail) {
            return new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail));
        }
    } catch (_) { /* тело не JSON — не страшно */ }
    return new Error(`HTTP ${resp.status}`);
}

searchBtn.addEventListener("click", async () => {
    const text = queryEl.value.trim();
    if (!text) {
        setStatus("Введите поисковый запрос", true);
        return;
    }

    searchBtn.disabled = true;
    setStatus("Ищем вакансии на hh.ru...");
    resultsCard.classList.add("hidden");
    letterCard.classList.add("hidden");

    try {
        const body = {
            text,
            area: Number(areaEl.value),
            per_page: 20,
            experience: experienceEl.value || null,
            schedule: scheduleEl.value || null,
        };

        const resp = await fetch(`${API}/api/vacancies`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
        });

        if (!resp.ok) {
            throw await buildError(resp);
        }

        const data = await resp.json();
        renderVacancies(data.items);
        resultsCard.classList.remove("hidden");
        setStatus(`Найдено вакансий: ${data.found}. Показаны первые ${data.items.length}.`);
    } catch (err) {
        setStatus(`Ошибка: ${err.message}`, true);
    } finally {
        searchBtn.disabled = false;
    }
});

function renderVacancies(items) {
    vacanciesEl.innerHTML = "";
    if (!items.length) {
        vacanciesEl.innerHTML = "<p>Ничего не найдено. Попробуйте изменить запрос.</p>";
        return;
    }

    items.forEach(v => {
        const div = document.createElement("div");
        div.className = "vacancy";

        const salary = v.salary
            ? `${v.salary.from ? "от " + v.salary.from : ""} ${v.salary.to ? "до " + v.salary.to : ""} ${v.salary.currency || ""}`.trim()
            : "зарплата не указана";

        div.innerHTML = `
            <h3>${escapeHtml(v.name)}</h3>
            <div class="meta">${escapeHtml(v.employer)} · ${escapeHtml(v.area)} · ${escapeHtml(salary)} · ${escapeHtml(v.experience)}</div>
            <div class="req">${escapeHtml(v.requirement || "Требования не указаны в сниппете")}</div>
            <button data-id="${v.id}" data-name="${escapeHtml(v.name)}">Сгенерировать письмо</button>
        `;

        div.querySelector("button").addEventListener("click", () => generateLetter(v.id, v.name));
        vacanciesEl.appendChild(div);
    });
}

async function generateLetter(vacancyId, vacancyName) {
    const resume = resumeEl.value.trim();
    if (!resume) {
        setStatus("Введите текст резюме — без него письмо будет шаблонным", true);
        resumeEl.focus();
        return;
    }
    if (resume.length < 50) {
        setStatus("Резюме слишком короткое — опишите навыки и проекты подробнее (минимум 50 символов)", true);
        resumeEl.focus();
        return;
    }

    setStatus(`Генерируем письмо для «${vacancyName}»...`);
    letterCard.classList.add("hidden");

    try {
        const resp = await fetch(`${API}/api/generate`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ resume_text: resume, vacancy_id: vacancyId }),
        });

        if (!resp.ok) {
            throw await buildError(resp);
        }

        const data = await resp.json();
        letterMeta.textContent = `Вакансия: ${vacancyName}`;
        letterText.textContent = data.letter;
        letterCard.classList.remove("hidden");
        setStatus("Письмо готово.");
        letterCard.scrollIntoView({ behavior: "smooth" });
    } catch (err) {
        setStatus(`Ошибка: ${err.message}`, true);
    }
}

copyBtn.addEventListener("click", async () => {
    try {
        await navigator.clipboard.writeText(letterText.textContent);
        copyBtn.textContent = "Скопировано!";
        setTimeout(() => (copyBtn.textContent = "Скопировать письмо"), 1500);
    } catch {
        setStatus("Не удалось скопировать автоматически. Выделите текст вручную.", true);
    }
});

function escapeHtml(str) {
    return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
}