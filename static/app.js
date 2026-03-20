const form = document.getElementById("query-form");
const questionInput = document.getElementById("question");
const submitButton = document.getElementById("submit-button");
const clearButton = document.getElementById("clear-button");
const status = document.getElementById("status");
const chatThread = document.getElementById("chat-thread");

function createMessage(role, text = "") {
  const article = document.createElement("article");
  article.className = `message ${role}`;

  const roleLabel = document.createElement("div");
  roleLabel.className = "message-role";
  roleLabel.textContent = role === "user" ? "You" : "Assistant";

  const body = document.createElement("div");
  body.className = "message-body";
  body.textContent = text;

  article.append(roleLabel, body);
  chatThread.appendChild(article);
  chatThread.scrollTop = chatThread.scrollHeight;

  return { article, body };
}

function setAssistantMeta(messageElement, payload) {
  const existingMeta = messageElement.querySelector(".message-meta");
  if (existingMeta) {
    existingMeta.remove();
  }

  const hasCitationChunk = typeof payload.citation_chunk === "string" && payload.citation_chunk.trim().length > 0;
  const hasCitationPage = payload.citation_source_page != null;
  if (!hasCitationChunk && !hasCitationPage) {
    return;
  }

  const meta = document.createElement("div");
  meta.className = "message-meta";

  const metaTitle = document.createElement("div");
  metaTitle.className = "message-meta-title";
  metaTitle.textContent = "Citation";
  meta.appendChild(metaTitle);

  if (hasCitationPage) {
    const metaPage = document.createElement("div");
    metaPage.className = "message-meta-page";
    metaPage.textContent = `Page ${payload.citation_source_page}`;
    meta.appendChild(metaPage);
  }

  if (hasCitationChunk) {
    const metaChunk = document.createElement("blockquote");
    metaChunk.className = "message-meta-chunk";
    metaChunk.textContent = payload.citation_chunk;
    meta.appendChild(metaChunk);
  }

  messageElement.appendChild(meta);
}

function resetChat() {
  chatThread.innerHTML = "";
  const intro = createMessage("assistant", "Ask a question about the filing and I will stream the answer here.");
  intro.article.classList.add("intro-message");
}

async function streamSse(url, payload, handlers) {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "Accept": "text/event-stream",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok || !response.body) {
    const message = await response.text();
    throw new Error(message || "The request failed.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }

    buffer += decoder.decode(value, { stream: true });
    const events = buffer.split("\n\n");
    buffer = events.pop() || "";

    for (const rawEvent of events) {
      const lines = rawEvent.split("\n");
      let eventName = "message";
      const dataLines = [];

      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
          continue;
        }

        if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (!dataLines.length) {
        continue;
      }

      const data = JSON.parse(dataLines.join("\n"));

      if (eventName === "error") {
        handlers.onError?.(data);
        continue;
      }

      handlers.onMessage?.(data);
    }
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const question = questionInput.value.trim();
  if (!question) {
    status.textContent = "Enter a question first.";
    return;
  }

  if (chatThread.querySelector(".intro-message")) {
    chatThread.innerHTML = "";
  }

  createMessage("user", question);
  const assistantMessage = createMessage("assistant", "");
  assistantMessage.article.classList.add("streaming");
  assistantMessage.article.classList.add("progress");

  submitButton.disabled = true;
  clearButton.disabled = true;
  status.textContent = "Thinking...";
  questionInput.value = "";

  try {
    await streamSse("/query/stream", { question }, {
      onMessage(payload) {
        if (payload.type === "progress" && typeof payload.content === "string") {
          assistantMessage.body.textContent = payload.content;
          status.textContent = payload.content;
          chatThread.scrollTop = chatThread.scrollHeight;
          return;
        }

        if (payload.type === "token" && typeof payload.content === "string") {
          if (assistantMessage.article.classList.contains("progress")) {
            assistantMessage.body.textContent = "";
            assistantMessage.article.classList.remove("progress");
          }
          assistantMessage.body.textContent += payload.content;
          chatThread.scrollTop = chatThread.scrollHeight;
          status.textContent = "Streaming...";
          return;
        }

        if (payload.type === "final" && payload.response) {
          if (typeof payload.response.message === "string" && payload.response.message.length) {
            assistantMessage.body.textContent = payload.response.message;
          }
          assistantMessage.article.classList.remove("progress");
          setAssistantMeta(assistantMessage.article, payload.response);
          assistantMessage.article.classList.remove("streaming");
          status.textContent = "Done.";
        }
      },
      onError(payload) {
        throw new Error(payload.message || "The request failed.");
      },
    });

    if (!assistantMessage.body.textContent.trim()) {
      assistantMessage.body.textContent = "No response returned.";
    }
  } catch (error) {
    assistantMessage.body.textContent = "The request failed.";
    assistantMessage.article.classList.remove("progress");
    assistantMessage.article.classList.remove("streaming");
    status.textContent = error instanceof Error ? error.message : "Unknown error";
  } finally {
    submitButton.disabled = false;
    clearButton.disabled = false;
    questionInput.focus();
  }
});

clearButton.addEventListener("click", () => {
  resetChat();
  status.textContent = "";
  questionInput.value = "";
  questionInput.focus();
});

resetChat();
