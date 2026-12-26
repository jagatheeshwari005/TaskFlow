// TaskFlow frontend helpers

document.addEventListener("DOMContentLoaded", () => {
    // 1. Password visibility toggle buttons
    document.querySelectorAll("[data-toggle-password]").forEach((button) => {
        button.addEventListener("click", () => {
            const targetId = button.getAttribute("data-toggle-password");
            const input = document.getElementById(targetId);
            if (!input) return;

            const isPassword = input.type === "password";
            input.type = isPassword ? "text" : "password";

            const icon = button.querySelector("i");
            if (icon) {
                icon.className = isPassword ? "bi bi-eye-slash" : "bi bi-eye";
            }
            button.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
        });
    });

    // 2. Responsive mobile sidebar toggle + backdrop
    const sidebarToggle = document.getElementById("sidebarToggle");
    const appSidebar = document.getElementById("appSidebar");
    const sidebarBackdrop = document.getElementById("sidebarBackdrop");

    const closeSidebar = () => {
        if (appSidebar) appSidebar.classList.remove("open");
        if (sidebarBackdrop) sidebarBackdrop.classList.remove("show");
    };

    if (sidebarToggle && appSidebar) {
        sidebarToggle.addEventListener("click", (event) => {
            event.stopPropagation();
            const isOpen = appSidebar.classList.toggle("open");
            if (sidebarBackdrop) {
                sidebarBackdrop.classList.toggle("show", isOpen);
            }
        });

        if (sidebarBackdrop) {
            sidebarBackdrop.addEventListener("click", closeSidebar);
        }

        document.addEventListener("keydown", (event) => {
            if (event.key === "Escape") closeSidebar();
        });
    }

    // 3. Delete Task confirmation modal wiring
    const deleteModal = document.getElementById("deleteTaskModal");
    if (deleteModal) {
        deleteModal.addEventListener("show.bs.modal", (event) => {
            const triggerButton = event.relatedTarget;
            if (!triggerButton) return;

            const deleteUrl = triggerButton.getAttribute("data-delete-url");
            const taskTitle = triggerButton.getAttribute("data-task-title") || "this task";

            const form = document.getElementById("deleteTaskForm");
            const titleElement = document.getElementById("deleteTaskTitle");

            if (form && deleteUrl) {
                form.setAttribute("action", deleteUrl);
            }
            if (titleElement) {
                titleElement.textContent = taskTitle;
            }
        });
    }

    // 4. Module 4: Quick-pick available time buttons on the dashboard
    const minutesInput = document.getElementById("available_minutes");
    const presetButtons = document.querySelectorAll("[data-time-preset]");
    if (minutesInput && presetButtons.length > 0) {
        const syncActivePreset = (value) => {
            presetButtons.forEach((btn) => {
                const isMatch = btn.getAttribute("data-time-preset") === String(value).trim();
                btn.classList.toggle("btn-primary", isMatch);
                btn.classList.toggle("btn-outline-primary", !isMatch);
            });
        };

        presetButtons.forEach((btn) => {
            btn.addEventListener("click", () => {
                const value = btn.getAttribute("data-time-preset");
                minutesInput.value = value;
                syncActivePreset(value);
                minutesInput.focus();
            });
        });

        minutesInput.addEventListener("input", () => {
            syncActivePreset(minutesInput.value);
        });
    }

    // 5. Module 5: Focus Mode live timer (display-only; server timestamps remain truth)
    const timerEl = document.getElementById("focusTimer");
    if (timerEl) {
        const status = timerEl.getAttribute("data-session-status");
        const baseSeconds = parseInt(timerEl.getAttribute("data-elapsed-seconds") || "0", 10);
        const isActive = status === "Running" || status === "Paused";

        const formatHms = (totalSeconds) => {
            const safe = Math.max(0, Math.floor(totalSeconds));
            const h = Math.floor(safe / 3600);
            const m = Math.floor((safe % 3600) / 60);
            const s = safe % 60;
            return [h, m, s].map((v) => String(v).padStart(2, "0")).join(":");
        };

        if (status === "Running") {
            // Anchor to Date.now() so browser tab throttling never causes clock drift.
            const anchorMs = Date.now();
            const originalTitle = document.title;

            const updateDisplay = () => {
                const extraSeconds = Math.floor((Date.now() - anchorMs) / 1000);
                const formatted = formatHms(baseSeconds + extraSeconds);
                timerEl.textContent = formatted;
                document.title = `${formatted} · Focus Mode · TaskFlow`;
            };

            updateDisplay();
            setInterval(updateDisplay, 1000);

            window.addEventListener("pagehide", () => {
                document.title = originalTitle;
            });
        } else {
            timerEl.textContent = formatHms(baseSeconds);
        }

        // Gentle warning on accidental tab close / navigation while a session is active.
        // Skip the warning when the user clicks a legitimate Focus Mode action button.
        if (isActive) {
            let isActionSubmit = false;
            document.querySelectorAll(".focus-action-form").forEach((form) => {
                form.addEventListener("submit", () => {
                    isActionSubmit = true;
                });
            });

            window.addEventListener("beforeunload", (event) => {
                if (!isActionSubmit && status === "Running") {
                    event.preventDefault();
                    event.returnValue = "";
                }
            });
        }
    }

    // 6. Focus Mode task selector auto-refreshes preview details when user changes selection
    const taskSelect = document.getElementById("focusTaskSelect");
    if (taskSelect && taskSelect.getAttribute("data-preview-base")) {
        taskSelect.addEventListener("change", () => {
            const baseUrl = taskSelect.getAttribute("data-preview-base");
            const taskId = taskSelect.value;
            if (taskId) {
                window.location.href = `${baseUrl}?task_id=${encodeURIComponent(taskId)}`;
            }
        });
    }
});
