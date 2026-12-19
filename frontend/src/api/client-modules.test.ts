import { afterEach, describe, expect, it, vi } from 'vitest';

vi.mock('./http', () => ({
  request: vi.fn(),
  uploadBinary: vi.fn(),
  ApiError: class ApiError extends Error {
    status: number;
    code: string | null;
    constructor(status: number, code: string | null, message: string) {
      super(message);
      this.status = status;
      this.code = code;
    }
  },
  putToPresignedUrl: vi.fn(),
}));

import { request, uploadBinary } from './http';
import {
  answerClarification,
  bulkReviewCards,
  createJob,
  deleteCardMedia,
  editCard,
  fetchAdminEvidence,
  fetchAdminJob,
  fetchAdminJobs,
  fetchAdminPrices,
  fetchCard,
  fetchCards,
  fetchJobProgress,
  fetchMeta,
  fetchQualityReport,
  restartFailedScope,
  restoreAdminJob,
  reviewCard,
  sendUserRequest,
  uploadCardMedia,
} from './client';

const mockedRequest = vi.mocked(request);
const mockedUploadBinary = vi.mocked(uploadBinary);

describe('API client modules', () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it('формирует пути jobs/meta', async () => {
    mockedRequest.mockResolvedValue({});
    await fetchMeta();
    await createJob({ task_description: 'd' });
    await fetchJobProgress('job-1');
    await fetchQualityReport('job-1');

    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/meta');
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/jobs', {
      method: 'POST',
      body: { task_description: 'd' },
    });
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/jobs/job-1/progress');
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/jobs/job-1/quality-report');
  });

  it('формирует пути cards и review', async () => {
    mockedRequest.mockResolvedValue({});
    await fetchCards('job-1');
    await fetchCard('card-1');
    await reviewCard('card-1', { version: 1, fingerprint: 'fp', decision: 'APPROVED' });
    await bulkReviewCards({
      decision: 'REJECTED',
      items: [{ card_id: 'c1', version: 1, fingerprint: 'fp' }],
    });
    await answerClarification('q1', { answer_text: 'yes' });
    await sendUserRequest('card-1', { text: 'help' });

    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards?job_id=job-1');
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards/card-1');
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards/card-1/review', {
      method: 'POST',
      body: { version: 1, fingerprint: 'fp', decision: 'APPROVED' },
    });
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards/clarifications/q1/answer', {
      method: 'POST',
      body: { answer_text: 'yes' },
    });

    const photo = new File(['png-bytes'], 'front photo.png', { type: 'image/png' });
    mockedUploadBinary.mockResolvedValue({});
    await editCard('card-1', {
      expected_version: 1,
      expected_fingerprint: 'fp',
      fields: { title: 'Updated' },
      clear_price: true,
    });
    await uploadCardMedia('card-1', photo);
    await deleteCardMedia('card-1', 'm1');

    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards/card-1', {
      method: 'PATCH',
      body: {
        expected_version: 1,
        expected_fingerprint: 'fp',
        fields: { title: 'Updated' },
        clear_price: true,
      },
    });
    expect(mockedUploadBinary).toHaveBeenCalledWith(
      '/api/v1/cards/card-1/media?filename=front%20photo.png',
      photo,
      'image/png',
    );
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/cards/card-1/media/m1', {
      method: 'DELETE',
    });
  });

  it('передаёт admin actor в admin-эндпоинты', async () => {
    mockedRequest.mockResolvedValue([]);
    const auth = { actor: 'ops' };
    await fetchAdminJobs(auth);
    await fetchAdminJob('job-1', auth);
    await fetchAdminEvidence('job-1', auth);
    await fetchAdminPrices('job-1', auth);
    await restartFailedScope('job-1', { scope: 'failed' }, auth);
    await restoreAdminJob('job-1', auth);

    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/admin/jobs', { adminActor: 'ops' });
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/admin/jobs/job-1/restart', {
      method: 'POST',
      body: { scope: 'failed' },
      adminActor: 'ops',
    });
    expect(mockedRequest).toHaveBeenCalledWith('/api/v1/admin/jobs/job-1/restore', {
      method: 'POST',
      adminActor: 'ops',
    });
  });

  it('собирает query-параметры списка загрузок: пагинация, фильтры, сортировка, архив', async () => {
    mockedRequest.mockResolvedValue({ items: [], total: 0 });
    await fetchAdminJobs(
      { actor: 'ops' },
      {
        limit: 20,
        offset: 40,
        workflow_status: 'FAILED',
        processing_outcome: 'COMPLETED',
        archived: 'all',
        sort: 'updated_at',
        order: 'asc',
      },
    );

    expect(mockedRequest).toHaveBeenCalledWith(
      '/api/v1/admin/jobs?limit=20&offset=40&workflow_status=FAILED&processing_outcome=COMPLETED&archived=all&sort=updated_at&order=asc',
      { adminActor: 'ops' },
    );
  });
});
