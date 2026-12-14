(() => {
  function applyPatch(patch) {
    Object.entries(patch || {}).forEach(([selector, changes]) => {
      const target = document.querySelector(selector);
      if (!target || !changes || typeof changes !== "object") {
        return;
      }

      Object.entries(changes).forEach(([property, value]) => {
        try {
          target[property] = value;
        } catch (error) {
          console.warn("json-actions: failed to apply patch", selector, property, error);
        }
      });
    });
  }

  function buildRequest(element) {
    const configured = element.getAttribute("url");
    if (!configured) {
      return null;
    }

    const url = new URL(configured, window.location.origin);
    if (element.tagName === "FORM") {
      const method = (element.getAttribute("method") || "get").toUpperCase();
      const formData = new FormData(element);
      if (method === "POST") {
        return { url: url.toString(), method: "POST", body: formData };
      }
      const params = new URLSearchParams(formData);
      params.forEach((value, key) => {
        url.searchParams.set(key, value);
      });
      return { url: url.toString(), method: "GET", body: null };
    }

    return { url: url.toString(), method: "GET", body: null };
  }

  function updateHistory(element, request, event) {
    if (element.tagName === "A") {
      const nextUrl = element.getAttribute("href") || request.url;
      if (!nextUrl) {
        return;
      }
      window.history.pushState({ url: nextUrl }, "", nextUrl);
      window.scrollTo({ top: 0, behavior: "auto" });
      return;
    }

    if (element.tagName === "FORM" && request.method === "GET") {
      const action = element.getAttribute("action") || window.location.pathname;
      const shareUrl = new URL(action, window.location.origin);
      const formData = new FormData(element);
      const params = new URLSearchParams(formData);
      params.forEach((value, key) => {
        if (value !== "") {
          shareUrl.searchParams.set(key, value);
        }
      });
      const nextUrl = shareUrl.pathname + shareUrl.search;
      const isLiveInput = event && event.type === "input";
      if (isLiveInput) {
        window.history.replaceState({ url: nextUrl }, "", nextUrl);
      } else if (nextUrl !== window.location.pathname + window.location.search) {
        window.history.pushState({ url: nextUrl }, "", nextUrl);
      }
    }
  }

  async function fetchPatch(request) {
    const options = {
      method: request.method || "GET",
      headers: {
        Accept: "application/json",
        "X-Requested-With": "json-runtime",
      },
    };
    if (request.body) {
      options.body = request.body;
    }

    const response = await window.fetch(request.url, options);
    if (!response.ok) {
      throw new Error(`Request failed with ${response.status}`);
    }

    return response.json();
  }

  function bindElement(element) {
    const eventName = element.getAttribute("fn");
    if (!eventName) {
      return;
    }

    const handler = async (event) => {
      const request = buildRequest(element);
      if (!request) {
        return;
      }

      if (event) {
        event.preventDefault();
      }

      try {
        const patch = await fetchPatch(request);
        applyPatch(patch);
        updateHistory(element, request, event);
        window.bindJsonActions();
      } catch (error) {
        if (element.tagName === "A" && element.href) {
          window.location.assign(element.href);
          return;
        }

        if (element.tagName === "FORM") {
          element.submit();
          return;
        }

        console.warn("json-actions: falling back", error);
      }
    };

    element[eventName] = handler;

    if (element.tagName === "FORM" && eventName !== "onsubmit") {
      element.onsubmit = handler;
    }
  }

  function bindHelpers() {
    document.querySelectorAll("[data-copy-target]").forEach((button) => {
      if (button.dataset.copyBound === "1") {
        return;
      }
      button.dataset.copyBound = "1";
      button.addEventListener("click", async () => {
        const targetId = button.getAttribute("data-copy-target");
        const target = targetId ? document.getElementById(targetId) : null;
        if (!target) {
          return;
        }
        const text = target.textContent || "";
        try {
          await navigator.clipboard.writeText(text);
          const original = button.textContent;
          button.textContent = "Copied";
          window.setTimeout(() => {
            button.textContent = original;
          }, 1400);
        } catch (error) {
          console.warn("json-actions: clipboard copy failed", error);
        }
      });
    });

    document.querySelectorAll("[data-preset]").forEach((button) => {
      if (button.dataset.presetBound === "1") {
        return;
      }
      button.dataset.presetBound = "1";
      button.addEventListener("click", () => {
        const form = button.closest("form");
        if (!form) {
          return;
        }
        try {
          const preset = JSON.parse(button.getAttribute("data-preset") || "{}");
          Object.entries(preset).forEach(([key, value]) => {
            const input = form.querySelector(`[name="${key}"]`);
            if (input) {
              input.value = value;
            }
          });
          if (typeof form.onsubmit === "function") {
            form.onsubmit(new Event("submit", { cancelable: true }));
          } else {
            form.submit();
          }
        } catch (error) {
          console.warn("json-actions: invalid preset", error);
        }
      });
    });
  }

  window.bindJsonActions = () => {
    document.querySelectorAll("[url][fn]").forEach(bindElement);
    bindHelpers();
  };

  window.addEventListener("popstate", async () => {
    try {
      const patch = await fetchPatch({ url: window.location.href, method: "GET" });
      applyPatch(patch);
      window.bindJsonActions();
      window.scrollTo({ top: 0, behavior: "auto" });
    } catch (error) {
      window.location.reload();
    }
  });

  window.addEventListener("load", () => {
    window.bindJsonActions();
  });
})();
