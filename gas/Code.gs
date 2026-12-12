/**
 * LexCite Google Drive Pending Queue Web App (Google Apps Script)
 *
 * Setup:
 * 1. Go to https://script.google.com/ -> New project -> Paste this entire file.
 * 2. Click Deploy -> New deployment -> Type: Web app
 *    - Execute as: Me (your Google account)
 *    - Who has access: Anyone
 * 3. Copy the Web App URL (https://script.google.com/macros/s/.../exec)
 *    and save it as GitHub Repository Variable `NEXT_PUBLIC_GAS_QUEUE_URL`.
 */

const QUEUE_FILENAME = "pending_queue.json";
const MAX_PENDING_ITEMS = 200;

const JID_REGEX = /^[A-Z0-9]{3,6},\d{2,3},[^,\s]{1,12},\d{1,8},\d{8},\d{1,3}$/i;
const URL_REGEX = /^https?:\/\/judgment\.judicial\.gov\.tw\/(?:LAW_Mobile_FJUD\/)?FJUD\/data\.aspx\?/i;

function jsonResponse(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function getTargetFolderId() {
  const folderId = String(
    PropertiesService.getScriptProperties().getProperty("GDRIVE_FOLDER_ID") || ""
  ).trim();
  if (!folderId) {
    throw new Error("GAS 尚未設定 GDRIVE_FOLDER_ID 指令碼屬性。");
  }
  return folderId;
}

function getOrCreateQueueFile() {
  const folder = DriveApp.getFolderById(getTargetFolderId());
  const files = folder.getFilesByName(QUEUE_FILENAME);
  if (files.hasNext()) {
    return files.next();
  }
  return folder.createFile(QUEUE_FILENAME, "[]", MimeType.PLAIN_TEXT);
}

function readQueue(file) {
  const text = file.getBlob().getDataAsString("UTF-8").trim();
  if (!text) return [];
  try {
    const parsed = JSON.parse(text);
    return Array.isArray(parsed) ? parsed : [];
  } catch (err) {
    return [];
  }
}

function doGet() {
  const file = getOrCreateQueueFile();
  const queue = readQueue(file);
  const pending = queue
    .filter(
      (item) =>
        item.status === "pending" ||
        item.status === "processing" ||
        item.status === "waiting_archive" ||
        item.status === "graphed"
    )
    .map((item) => ({
      fjudId: item.fjudId,
      url: item.url,
      status: item.status || "pending",
      note: item.note || "",
      createdAt: item.createdAt || "",
    }))
    .reverse();
  return jsonResponse({
    ok: true,
    pendingCount: pending.filter((item) => item.status === "pending").length,
    waitingArchiveCount: pending.filter((item) => item.status === "waiting_archive").length,
    graphedCount: pending.filter((item) => item.status === "graphed").length,
    totalCount: queue.length,
    pendingIds: pending.map((item) => item.fjudId),
    pendingItems: pending,
  });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(10000);
  } catch (err) {
    return jsonResponse({ ok: false, error: "系統忙碌中，請稍後再試。" });
  }

  try {
    const raw = (e && e.postData && e.postData.contents) ? e.postData.contents : "";
    const payload = JSON.parse(raw || "{}");
    const action = String(payload.action || "enqueue").trim().toLowerCase();
    const fjudId = String(payload.fjudId || "").trim();

    if (
      action === "mark_done" ||
      action === "mark_failed" ||
      action === "mark_processing" ||
      action === "mark_graphed" ||
      action === "mark_waiting_archive"
    ) {
      const expectedKey = String(
        PropertiesService.getScriptProperties().getProperty("ADMIN_KEY") || ""
      ).trim();
      const providedKey = String(payload.adminKey || "").trim();

      if (!expectedKey) {
        return jsonResponse({ ok: false, error: "GAS 尚未設定 ADMIN_KEY 指令碼屬性。" });
      }
      if (!providedKey || providedKey !== expectedKey) {
        return jsonResponse({ ok: false, error: "Unauthorized: adminKey 無效。" });
      }
      if (!JID_REGEX.test(fjudId)) {
        return jsonResponse({ ok: false, error: "司法院判決書 ID 格式不符。" });
      }

      const file = getOrCreateQueueFile();
      const queue = readQueue(file);
      const newStatus = action.replace("mark_", "");
      const now = new Date().toISOString();
      let updatedCount = 0;

      for (let i = 0; i < queue.length; i++) {
        const item = queue[i];
        if (String(item.fjudId || "").toLowerCase() === fjudId.toLowerCase()) {
          item.status = newStatus;
          item.updatedAt = now;
          if (action === "mark_failed" && payload.error) {
            item.error = String(payload.error).slice(0, 500);
          }
          if (payload.note) {
            item.note = String(payload.note).slice(0, 200);
          } else if (newStatus === "graphed" || newStatus === "done") {
            delete item.note;
          }
          updatedCount++;
        }
      }

      if (updatedCount === 0) {
        return jsonResponse({ ok: false, error: `佇列中找不到 ${fjudId}。` });
      }

      file.setContent(JSON.stringify(queue, null, 2));
      return jsonResponse({
        ok: true,
        status: newStatus,
        fjudId: fjudId,
        updatedCount: updatedCount,
      });
    }

    const url = String(payload.url || "").trim();
    if (!URL_REGEX.test(url)) {
      return jsonResponse({ ok: false, error: "僅接受司法院裁判書系統連結（judgment.judicial.gov.tw）。" });
    }
    if (!JID_REGEX.test(fjudId)) {
      return jsonResponse({ ok: false, error: "司法院判決書 ID 格式不符。" });
    }

    const file = getOrCreateQueueFile();
    const queue = readQueue(file);

    const existing = queue.find(
      (item) =>
        String(item.fjudId || "").toLowerCase() === fjudId.toLowerCase() &&
        (item.status === "pending" || item.status === "processing")
    );
    if (existing) {
      return jsonResponse({
        ok: true,
        status: "already_queued",
        fjudId: existing.fjudId,
        message: `此判決書（${existing.fjudId}）已在 Google Drive 待解析佇列中。`,
      });
    }

    const pendingCount = queue.filter((item) => item.status === "pending").length;
    if (pendingCount >= MAX_PENDING_ITEMS) {
      return jsonResponse({
        ok: false,
        error: `目前待解析佇列已達上限（${MAX_PENDING_ITEMS} 筆），請稍後再試。`,
      });
    }

    queue.push({
      fjudId: fjudId,
      url: url,
      status: "pending",
      createdAt: new Date().toISOString(),
    });
    file.setContent(JSON.stringify(queue, null, 2));

    return jsonResponse({
      ok: true,
      status: "queued",
      fjudId: fjudId,
      message: `已成功加入 Google Drive 待解析佇列（${fjudId}）。`,
    });
  } catch (err) {
    return jsonResponse({ ok: false, error: "請求格式錯誤：" + err.message });
  } finally {
    lock.releaseLock();
  }
}
