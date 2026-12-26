// TaskFlow frontend helpers (UI, Focus Timer, In-App & Desktop Notifications)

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
            if (sidebarBackdrop) sidebarBackdrop.classList.toggle("show", isOpen);
        });
        if (sidebarBackdrop) sidebarBackdrop.addEventListener("click", closeSidebar);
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

            if (form && deleteUrl) form.setAttribute("action", deleteUrl);
            if (titleElement) titleElement.textContent = taskTitle;
        });
    }

    // 4. Module 4: Quick-pick available time buttons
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

        minutesInput.addEventListener("input", () => syncActivePreset(minutesInput.value));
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

    const taskSelect = document.getElementById("focusTaskSelect");
    if (taskSelect && taskSelect.getAttribute("data-preview-base")) {
        taskSelect.addEventListener("change", () => {
            const baseUrl = taskSelect.getAttribute("data-preview-base");
            if (taskSelect.value) {
                window.location.href = `${baseUrl}?task_id=${encodeURIComponent(taskSelect.value)}`;
            }
        });
    }

    // 6. Module 6: Browser Notifications Permission UI (Settings page only; never auto-requests)
    const permBadge = document.getElementById("desktopPermissionBadge");
    const permBtn = document.getElementById("requestDesktopPermissionBtn");
    const permHelp = document.getElementById("desktopPermissionHelp");

    const updatePermissionUI = () => {
        if (!permBadge || !permBtn) return;

        if (!("Notification" in window)) {
            permBadge.textContent = "Not supported in this browser";
            permBadge.className = "badge badge-status-pending";
            permBtn.disabled = true;
            if (permHelp) {
                permHelp.textContent = "Your browser does not support desktop notifications. In-app notifications still work.";
            }
            return;
        }

        const perm = Notification.permission;
        if (perm === "granted") {
            permBadge.textContent = "Permission granted";
            permBadge.className = "badge badge-status-completed";
            permBtn.textContent = "Desktop Permission Enabled";
            permBtn.disabled = true;
            if (permHelp) {
                permHelp.textContent = "Make sure the Desktop Notifications toggle above is switched ON and saved.";
            }
        } else if (perm === "denied") {
            permBadge.textContent = "Permission blocked";
            permBadge.className = "badge badge-priority-high";
            permBtn.disabled = true;
            if (permHelp) {
                permHelp.textContent = "Notifications are blocked in your browser settings. Click the lock/info icon in the address bar to allow them.";
            }
        } else {
            permBadge.textContent = "Not requested yet";
            permBadge.className = "badge badge-priority-medium";
            permBtn.disabled = false;
            if (permHelp) {
                permHelp.textContent = "Click the button above when you are ready to grant browser permission.";
            }
        }
    };

    if (permBtn) {
        updatePermissionUI();
        permBtn.addEventListener("click", async () => {
            if (!("Notification" in window)) return;
            try {
                await Notification.requestPermission();
            } catch (_err) {
                // Gracefully ignore permission dialog errors
            }
            updatePermissionUI();
        });
    }

    // 7. Module 6: Live header bell & active-tab desktop notification polling
    const pollUrl = document.body.getAttribute("data-poll-url");
    const userId = document.body.getAttribute("data-user-id");

    if (pollUrl && userId) {
        const storageKey = `taskflow_shown_desktop_notifs_u${userId}`;

        const loadShownDesktopIds = () => {
            try {
                const parsed = JSON.parse(localStorage.getItem(storageKey) || "[]");
                return Array.isArray(parsed) ? parsed : [];
            } catch (_e) {
                return [];
            }
        };

        const saveShownDesktopIds = (ids) => {
            try {
                // Keep only the most recent 100 IDs in localStorage
                localStorage.setItem(storageKey, JSON.stringify(ids.slice(-100)));
            } catch (_e) {
                // Ignore storage quota / privacy mode issues
            }
        };

        const updateBadge = (el, count) => {
            if (!el) return;
            el.textContent = String(count);
            el.classList.toggle("d-none", count <= 0);
        };

        const renderDropdownList = (items, inAppEnabled) => {
            const container = document.getElementById("headerNotificationList");
            if (!container) return;

            container.innerHTML = "";
            if (!inAppEnabled) {
                const div = document.createElement("div");
                div.className = "p-4 text-center text-muted small";
                div.textContent = "In-app notifications are disabled in Settings.";
                container.appendChild(div);
                return;
            }

            if (!items || items.length === 0) {
                const div = document.createElement("div");
                div.className = "p-4 text-center text-muted small";
                div.textContent = "You're all caught up!";
                container.appendChild(div);
                return;
            }

            items.forEach((item) => {
                const link = document.createElement("a");
                link.href = item.open_url;
                link.className = `notif-dropdown-item${item.is_read ? "" : " is-unread"}`;

                const topRow = document.createElement("div");
                topRow.className = "d-flex justify-content-between align-items-start gap-2";

                const titleEl = document.createElement("div");
                titleEl.className = "notif-item-title";
                titleEl.textContent = item.title;
                topRow.appendChild(titleEl);

                if (!item.is_read) {
                    const pip = document.createElement("span");
                    pip.className = "unread-pip";
                    topRow.appendChild(pip);
                }

                const msgEl = document.createElement("div");
                msgEl.className = "notif-item-message";
                msgEl.textContent = item.message;

                const timeEl = document.createElement("div");
                timeEl.className = "notif-item-time";
                timeEl.textContent = item.created_at;

                link.appendChild(topRow);
                link.appendChild(msgEl);
                link.appendChild(timeEl);
                container.appendChild(link);
            });
        };

        const maybeShowDesktopAlerts = (candidates, desktopEnabled) => {
            if (!desktopEnabled) return;
            if (!("Notification" in window) || Notification.permission !== "granted") return;

            const shown = loadShownDesktopIds();
            const shownSet = new Set(shown);
            let shownThisTick = 0;

            for (const item of candidates || []) {
                if (shownSet.has(item.id)) continue;
                if (shownThisTick >= 3) break;

                try {
                    const desktopNotif = new Notification(item.title, {
                        body: item.message,
                        tag: `taskflow-notif-${item.id}`,
                    });
                    desktopNotif.onclick = () => {
                        window.focus();
                        window.location.href = item.open_url;
                    };
                } catch (_err) {
                    // Fail silently if browser blocks alert
                }
                shown.push(item.id);
                shownSet.add(item.id);
                shownThisTick += 1;
            }

            if (shownThisTick > 0) {
                saveShownDesktopIds(shown);
            }
        };

        const pollNotifications = async () => {
            try {
                const res = await fetch(pollUrl, { headers: { Accept: "application/json" } });
                if (!res.ok) return;
                const data = await res.json();
                updateBadge(document.getElementById("headerUnreadBadge"), data.unread_count);
                updateBadge(document.getElementById("sidebarUnreadBadge"), data.unread_count);
                renderDropdownList(data.recent, data.in_app_enabled);
                maybeShowDesktopAlerts(data.desktop_candidates, data.desktop_enabled);
            } catch (_err) {
                // Transient network errors are ignored until the next poll
            }
        };

        // Run once quickly (handles any new alerts right after load), then every 30s.
        setTimeout(pollNotifications, 1500);
        setInterval(pollNotifications, 30000);
    }
});
