/** Browser notifications for the end-of-day reminder. */

import { api, ApiError } from "./api";

const NOT_SUPPORTED =
  "This browser cannot show notifications. On an iPhone, add GoalGullak to your Home Screen first.";
const BLOCKED = "Notifications are blocked. Allow them for this site in your browser settings.";

function isSupported(): boolean {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function hasPushSubscription(): Promise<boolean> {
  if (!isSupported()) return false;
  const registration = await navigator.serviceWorker.getRegistration();
  return Boolean(await registration?.pushManager.getSubscription());
}

export async function subscribeToPush(publicKey: string): Promise<void> {
  if (!isSupported()) throw new ApiError(0, "push", NOT_SUPPORTED);
  if ((await Notification.requestPermission()) !== "granted") {
    throw new ApiError(0, "push", BLOCKED);
  }
  await navigator.serviceWorker.register("/sw.js");
  const registration = await navigator.serviceWorker.ready;
  const subscription = await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: publicKey,
  });
  const { endpoint, keys } = subscription.toJSON();
  await api("/push-subscriptions", { method: "POST", body: { endpoint, keys } });
}

export async function unsubscribeFromPush(): Promise<void> {
  const registration = await navigator.serviceWorker.getRegistration();
  const subscription = await registration?.pushManager.getSubscription();
  if (!subscription) return;
  await subscription.unsubscribe();
  await api(`/push-subscriptions?endpoint=${encodeURIComponent(subscription.endpoint)}`, {
    method: "DELETE",
  });
}
