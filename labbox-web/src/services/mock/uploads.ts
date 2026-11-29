import type { UploadTicket } from '@/contracts/domain';
import type { UploadService } from '@/services/types';
import { getMockConfig } from './config';
import { mockCall, mockFail, mockOk, nextId, sleep } from './request';

const MAX_BYTES = 50 * 1024 * 1024;
const ALLOWED_MIME = ['text/csv', 'application/pdf', 'application/caj'];
const ALLOWED_EXT = /\.(csv|pdf|caj)$/i;

function isAllowed(meta: { name: string; mime: string }): boolean {
  return ALLOWED_MIME.includes(meta.mime) || ALLOWED_EXT.test(meta.name);
}

export const mockUploadService: UploadService = {
  createUploadTicket: (meta) =>
    mockCall<UploadTicket>(() => {
      if (meta.size <= 0) {
        return mockFail('UNSUPPORTED_TYPE', '文件为空，请重新选择文件。');
      }
      if (meta.size > MAX_BYTES) {
        return mockFail(
          'FILE_TOO_LARGE',
          `文件为 ${(meta.size / 1024 / 1024).toFixed(1)} MB，超过 50 MB 上限，请压缩后重试。`,
        );
      }
      if (!isAllowed(meta)) {
        return mockFail('UNSUPPORTED_TYPE', '只支持 CSV、PDF 或 CAJ 文件，请换一个文件。');
      }

      const file_id = nextId('file');
      return {
        upload_url: `https://mock.labbox.local/object-storage/${file_id}`,
        file_id,
        expires_at: new Date(Date.now() + 15 * 60 * 1000).toISOString(),
        max_bytes: MAX_BYTES,
        allowed_mime: ALLOWED_MIME,
      };
    }),

  // 直传对象存储：真实实现用 XHR PUT ticket.upload_url，带进度回调；不经过后端 API。
  putToStorage: async (ticket, file, onProgress) => {
    if (Date.now() > new Date(ticket.expires_at).getTime()) {
      return mockFail('UNAUTHORIZED', '上传凭证已过期，请重新创建上传凭证。');
    }
    if (file.size > ticket.max_bytes) {
      return mockFail('FILE_TOO_LARGE', '文件超过上传凭证允许的大小，请重新选择。');
    }

    const { failureRate } = getMockConfig();
    if (failureRate > 0 && Math.random() < failureRate) {
      await sleep(320);
      onProgress?.(12);
      return mockFail(
        'INTERNAL',
        `Mock 直传随机失败（failureRate=${failureRate.toFixed(2)}），请重试。`,
        true,
      );
    }

    const totalMs = 1_000 + Math.random() * 2_000;
    const steps = 20;
    for (let step = 1; step <= steps; step += 1) {
      await sleep(totalMs / steps);
      onProgress?.(Math.round((step / steps) * 100));
    }

    return mockOk({ file_id: ticket.file_id });
  },
};
