type ApprovalStore = Pick<Storage, 'getItem' | 'setItem'>;

export function approveTransfer(
  source: { id: string; label: string; unencrypted: boolean } | null,
  zh: boolean,
  storage: ApprovalStore,
  ask: (text: string) => boolean,
) {
  if (!source?.unencrypted) return true;
  const key = 'ampilot.http-consent.v1.' + source.id;
  if (storage.getItem(key) === 'accepted') return true;
  const accepted = ask(zh
    ? `允许通过未加密的 HTTP 向${source.label} 发送内容吗？\n\n消息、相关对话记录和附件内容在传输途中可能被读取或篡改。请勿发送敏感信息。此浏览器会记住你对该来源的许可。`
    : `Send to ${source.label} over unencrypted HTTP?\n\nYour message, relevant chat history and attachment contents could be read or changed in transit. Avoid sensitive information. This browser will remember your permission for this source.`);
  if (accepted) storage.setItem(key, 'accepted');
  return accepted;
}
