"use strict";
const form = document.querySelector("#contact-form");
const statusText = document.querySelector("#status");
const submit = form.querySelector("button");
const messageBox = document.querySelector("#message");
function updateCount() {
  document.querySelector("#count").textContent = messageBox.value.length + " / 250 characters";
}
messageBox.addEventListener("input", updateCount);
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  const email = document.querySelector("#email").value.trim();
  const confirmation = document.querySelector("#confirmation").checked;
  const message = document.querySelector("#message").value.trim();
  if (!message) {
    statusText.textContent = "Please enter a message.";
    return;
  }
  submit.disabled = true;
  statusText.textContent = "Checking your message…";
  try {
    const response = await fetch("/contact", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({email, message, confirmation})
    });
    const data = await response.json();
    if (!response.ok || data.sent !== true) {
      statusText.textContent = typeof data.detail === "string" ? data.detail : "Please check your email and message.";
      return;
    }
    form.reset();
    updateCount();
    statusText.textContent = "Your inquiry was sent.";
    if (data.confirmation === "sent") statusText.textContent += " Your confirmation is on its way.";
    if (data.confirmation === "limited") statusText.textContent += " A confirmation email limit was reached, so no receipt was sent.";
    if (data.confirmation === "unconfirmed") statusText.textContent += " We couldn’t verify the confirmation email was sent.";
  } catch {
    statusText.textContent = "We couldn’t confirm whether your inquiry was sent.";
  } finally {
    submit.disabled = false;
  }
});
