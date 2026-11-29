import { apiFetch } from '@/lib/api';
import type { ApiResponse } from '@/contracts/api';
import type { UploadTicket } from '@/contracts/domain';
import type { UploadService } from '@/services/types';

function requestMeta() {
  const request_id =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `req-${Date.now().toString(36)}`;
  return { request_id, server_time: new Date().toISOString() };
}

export const httpUploadService: UploadService = {
  createUploadTicket: (file) =>
    apiFetch<UploadTicket>('/uploads/tickets', {
      method: 'POST',
      body: {
        file_name: file.name,
        size: file.size,
        mime: file.mime,
      },
    }),

  // 直传对象存储：PUT 预签名地址，带进度回调；不经过后端 API。
  putToStorage: (ticket, file, onProgress) =>
    new Promise<ApiResponse<{ file_id: string }>>((resolve) => {
      const meta = requestMeta();
      const xhr = new XMLHttpRequest();
      xhr.open('PUT', ticket.upload_url, true);
      if (file.type) xhr.setRequestHeader('Content-Type', file.type);

      xhr.upload.onprogress = (event) => {
        if (event.lengthComputable && event.total > 0) {
          onProgress?.(Math.round((event.loaded / event.total) * 100));
        }
      };

      xhr.onerror = () => {
        resolve({
          ok: false,
          error: {
            code: 'INTERNAL',
            message: '直传对象存储失败，请检查网络后重试。',
            retryable: true,
          },
          meta,
        });
      };

      xhr.onload = () => {
        if (xhr.status < 200 || xhr.status >= 300) {
          resolve({
            ok: false,
            error: {
              code: 'INTERNAL',
              message: `直传失败（HTTP ${xhr.status}），请重新获取上传凭证后再试。`,
              retryable: true,
            },
            meta,
          });
          return;
        }

        let file_id = ticket.file_id;
        try {
          const payload = JSON.parse(xhr.responseText) as
            | { file_id?: string }
            | { ok?: boolean; data?: { file_id?: string } };
          if ('data' in payload && payload.data?.file_id) file_id = payload.data.file_id;
          else if ('file_id' in payload && payload.file_id) file_id = payload.file_id;
        } catch {
          // 直传 204/空响应时沿用 ticket.file_id。
        }

        resolve({ ok: true, data: { file_id }, meta });
      };

      xhr.send(file);
    }),
};
