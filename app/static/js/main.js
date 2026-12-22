// TaskFlow frontend helpers (Module 1)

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
});
