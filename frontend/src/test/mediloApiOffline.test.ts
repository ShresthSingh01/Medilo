import { describe, expect, it, vi } from 'vitest';
import { getReport, getReportSources, getUserHistory } from '../api/medilo';

describe('medilo offline cache mirrors', () => {
  it('caches report and sources online and falls back offline when fetch fails', async () => {
    const sampleReport = {
      reportId: 'rep-offline-1',
      ready: true,
      language: 'en',
      privacyMode: 'local_only',
      data: {
        patient_info: {
          name: 'Test Senior',
          age: '70',
          gender: 'Male',
          centre: 'Local',
          date: 'Today',
          report_no: '101',
        },
        narrative_summary: 'Your blood markers are stable.',
        clinical_metrics: [
          {
            label: 'Hemoglobin',
            status: 'green',
            value_badge: '14.0 g/dL',
            description: 'Healthy reading.',
          },
        ],
      },
    };
    const sampleSources = {
      reportId: 'rep-offline-1',
      filename: 'lab.pdf',
      pages: [{ page: 1, lines: ['Hemoglobin | 14.0 g/dL'] }],
    };
    const sampleHistory = [
      {
        reportId: 'rep-offline-1',
        patientName: 'Test Senior',
        filename: 'lab.pdf',
        language: 'en',
        createdAt: '2026-12-16 10:00:00',
        metricCount: 1,
        urgentCount: 0,
        attentionCount: 0,
        normalCount: 1,
      },
    ];

    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(sampleReport), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify(sampleSources), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ items: sampleHistory }), { status: 200 }));

    vi.stubGlobal('fetch', fetchMock);

    const onlineRep = await getReport('rep-offline-1');
    expect(onlineRep.data?.narrative_summary).toBe('Your blood markers are stable.');
    const onlineSrc = await getReportSources('rep-offline-1');
    expect(onlineSrc.pages[0].lines[0]).toContain('14.0');
    const onlineHist = await getUserHistory();
    expect(onlineHist).toHaveLength(1);

    // Simulate clinic offline / network failure
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    const offlineRep = await getReport('rep-offline-1');
    expect(offlineRep.data?.clinical_metrics[0].label).toBe('Hemoglobin');
    const offlineSrc = await getReportSources('rep-offline-1');
    expect(offlineSrc.pages[0].page).toBe(1);
    const offlineHist = await getUserHistory();
    expect(offlineHist[0].reportId).toBe('rep-offline-1');
  });
});
