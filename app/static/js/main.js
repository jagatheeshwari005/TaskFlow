// TaskFlow frontend helpers

document.addEventListener("DOMContentLoaded", () => {
    // Password visibility toggle buttons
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

    // Mobile sidebar toggle
    const sidebarToggle = document.getElementById("sidebarToggle");
    const appSidebar = document.getElementById("appSidebar");
    if (sidebarToggle && appSidebar) {
        sidebarToggle.addEventListener("click", (event) => {
            event.stopPropagation();
            appSidebar.classList.toggle("open");
        });

        document.addEventListener("click", (event) => {
            if (
                appSidebar.classList.contains("open") &&
                !appSidebar.contains(event.target) &&
                event.target !== sidebarToggle
            ) {
                appSidebar.classList.remove("open");
            }
        });
    }

    // Wire the Delete Task confirmation modal with the clicked task's details.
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

    // Module 4: Quick-pick available time buttons on the dashboard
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
});
