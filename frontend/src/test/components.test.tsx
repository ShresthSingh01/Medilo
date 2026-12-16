import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { HistorySheet } from '../components/HistorySheet';
import { ImagingScanPanel } from '../components/ImagingScanPanel';
import { SourceDrawer } from '../components/SourceDrawer';
import type { ReportData } from '../types/medilo';
import { ReportView } from '../views/ReportView';
import { UploadView } from '../views/UploadView';

const mockAudio = {
  isPlaying: false,
  audioLevel: 0,
  currentTime: 0,
  duration: 0,
  activeSourceId: null,
  unlockAudio: vi.fn(),
  playAudio: vi.fn(),
  togglePlayPause: vi.fn(),
  stop: vi.fn(),
};

describe('UploadView privacy toggles & validation', () => {
  it('validates file extension and forwards redactPii + localOnly options on upload', async () => {
    const onUpload = vi.fn().mockResolvedValue(undefined);
    const onLoadDemo = vi.fn().mockResolvedValue(undefined);

    const { container } = render(
      <UploadView
        language="en"
        onLanguageChange={vi.fn()}
        onUpload={onUpload}
        onLoadDemo={onLoadDemo}
        onPulse={vi.fn()}
        isUploading={false}
        isLoadingDemo={false}
        error={null}
        audio={mockAudio}
      />
    );

    const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(fileInput).toBeTruthy();

    // Invalid file extension triggers alert
    const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(screen.getByRole('alert')).toBeInTheDocument();

    // Valid PDF + both privacy switches toggled on
    const goodPdf = new File(['%PDF-1.4 sample'], 'lab.pdf', { type: 'application/pdf' });
    fireEvent.change(fileInput, { target: { files: [goodPdf] } });

    const switches = screen.getAllByRole('switch');
    fireEvent.click(switches[0]);
    fireEvent.click(switches[1]);

    const analyzeButtons = screen.getAllByRole('button', { name: /analyze report/i });
    fireEvent.click(analyzeButtons[0]);

    await waitFor(() => {
      expect(onUpload).toHaveBeenCalledWith(goodPdf, 'en', {
        redactPii: true,
        localOnly: true,
      });
    });
  });
});

describe('ReportView critical triage, comparison & source drawer', () => {
  const criticalReport: ReportData = {
    report_type: 'lab',
    patient_info: {
      name: 'Ramesh Sharma',
      age: '67 Yrs',
      gender: 'Male',
      centre: 'Medilo Lab',
      date: '16 Dec 2026',
      report_no: 'MDL-901',
    },
    narrative_summary: 'HbA1c is elevated at 8.8%.',
    clinical_metrics: [
      {
        label: 'HbA1c',
        status: 'red',
        value_badge: '8.8 %',
        description: '3-month average sugar is high.',
        verified: true,
        source_page: 2,
        source_snippet: 'HbA1c | 8.8 % | Normal: 4.0 - 5.6 %',
        reference_range: '4.0-5.6%',
        urgency_triggered: true,
        urgency_threshold: '>8.0%',
      },
      {
        label: 'Hemoglobin',
        status: 'green',
        value_badge: '14.2 g/dL',
        description: 'Healthy blood count.',
        verified: true,
        source_page: 1,
        source_snippet: 'Hemoglobin | 14.2 g/dL',
      },
    ],
    critical_triage: {
      level: 'critical',
      headline: 'Critical Value Alert — Contact Your Doctor Promptly',
      guidance: 'HbA1c (8.8 %) crossed a critical clinical threshold.',
      triggered_markers: [{ label: 'HbA1c', value_badge: '8.8 %', threshold: '>8.0%' }],
    },
  };

  it('renders critical triage alert, comparison panel, and opens source drawer', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/history')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              items: [
                {
                  reportId: 'prev-1',
                  patientName: 'Ramesh Sharma',
                  filename: 'Older.pdf',
                  language: 'en',
                  createdAt: '2026-10-01',
                  metricCount: 2,
                  urgentCount: 0,
                  attentionCount: 1,
                  normalCount: 1,
                  reportType: 'lab',
                },
              ],
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes('/compare-reports')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              currentReportId: 'cur-1',
              previousReportId: 'prev-1',
              currentDate: '16 Dec 2026',
              previousDate: '01 Oct 2026',
              summary: 'Needs closer attention now: HbA1c.',
              improvedCount: 0,
              worsenedCount: 1,
              items: [
                {
                  marker: 'HbA1c',
                  changeType: 'worsened',
                  currentValue: '8.8 %',
                  previousValue: '6.3 %',
                  delta: 2.5,
                },
              ],
            }),
            { status: 200 }
          )
        );
      }
      if (url.includes('/sources')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              reportId: 'cur-1',
              filename: 'Current.pdf',
              pages: [
                { page: 1, lines: ['Hemoglobin | 14.2 g/dL'] },
                { page: 2, lines: ['HbA1c | 8.8 % | Normal: 4.0 - 5.6 %'] },
              ],
            }),
            { status: 200 }
          )
        );
      }
      return Promise.resolve(new Response('{}', { status: 200 }));
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <ReportView
        reportId="cur-1"
        data={criticalReport}
        language="en"
        privacyMode="local_only"
        isSignedIn={true}
        onReset={vi.fn()}
        audio={mockAudio}
      />
    );

    expect(screen.getByRole('alert')).toHaveTextContent(/Critical Value Alert/i);
    expect(screen.getByText('Local-Only')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Needs closer attention now: HbA1c/i)).toBeInTheDocument();
    });

    // Open SourceDrawer from header button
    fireEvent.click(screen.getByRole('button', { name: /Source Pages/i }));
    await waitFor(() => {
      expect(screen.getByRole('dialog', { name: /Source Evidence Drawer/i })).toBeInTheDocument();
      expect(screen.getByText('Hemoglobin | 14.2 g/dL')).toBeInTheDocument();
    });
  });
});

describe('SourceDrawer highlighting & keyboard navigation', () => {
  it('jumps to cited page, highlights snippet, and closes on Escape', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            reportId: 'src-1',
            filename: 'Multi.pdf',
            pages: [
              { page: 1, lines: ['Patient Header'] },
              { page: 2, lines: ['LDL Cholesterol | 146 mg/dL | Optimal: < 100'] },
            ],
          }),
          { status: 200 }
        )
      )
    );

    const onClose = vi.fn();
    render(
      <SourceDrawer
        open={true}
        reportId="src-1"
        initialPage={2}
        highlightSnippet="LDL Cholesterol | 146 mg/dL"
        language="en"
        onClose={onClose}
      />
    );

    await waitFor(() => {
      const mark = screen.getByText('LDL Cholesterol | 146 mg/dL | Optimal: < 100');
      expect(mark.tagName).toBe('MARK');
    });

    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe('ImagingScanPanel multi-slice & caliper controls', () => {
  it('scrubs DICOM slices and computes caliper mm distance', () => {
    const imagingData: ReportData = {
      report_type: 'imaging',
      preview_data_url: 'data:image/jpeg;base64,AAA',
      patient_info: { name: 'Scan', age: '60', gender: 'M', centre: 'Rad', date: 'Today', report_no: '1' },
      narrative_summary: 'Chest CT slice stack.',
      clinical_metrics: [],
      imaging_findings: {
        modality: 'CT',
        body_part: 'CHEST',
        scan_quality: 'Clear',
        observations: ['Lung fields visible'],
        questions_for_doctor: ['Any follow-up?'],
        slices: ['data:image/jpeg;base64,S1', 'data:image/jpeg;base64,S2', 'data:image/jpeg;base64,S3'],
        slice_count: 3,
        pixel_spacing: [0.5, 0.5],
      },
    };

    render(<ImagingScanPanel data={imagingData} language="en" />);

    expect(screen.getByText('2 / 3')).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('Next slice'));
    expect(screen.getByText('3 / 3')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Measure/i }));
    const img = screen.getByAltText('CT CHEST');
    Object.defineProperty(img, 'naturalWidth', { value: 200 });
    Object.defineProperty(img, 'naturalHeight', { value: 200 });
    fireEvent.load(img);

    const canvas = img.parentElement as HTMLElement;
    vi.spyOn(canvas, 'getBoundingClientRect').mockReturnValue({
      left: 0,
      top: 0,
      width: 200,
      height: 200,
      right: 200,
      bottom: 200,
      x: 0,
      y: 0,
      toJSON: () => {},
    });

    fireEvent.click(canvas, { clientX: 20, clientY: 20 });
    fireEvent.click(canvas, { clientX: 120, clientY: 20 });
    expect(screen.getByText('50.0 mm')).toBeInTheDocument();
  });
});

describe('HistorySheet & TrendsPanel', () => {
  it('switches to Health Trends tab and renders biomarker SVG chart', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/history')) {
          return Promise.resolve(new Response(JSON.stringify({ items: [] }), { status: 200 }));
        }
        return Promise.resolve(
          new Response(
            JSON.stringify({
              reportCount: 2,
              series: [
                {
                  marker: 'HbA1c',
                  category: 'blood_sugar',
                  unit: '%',
                  normalRange: '4.0-5.6%',
                  normalMin: 4.0,
                  normalMax: 5.6,
                  latestValue: 6.1,
                  latestBadge: '6.1 %',
                  latestStatus: 'yellow',
                  latestDelta: -1.1,
                  trendDirection: 'down',
                  points: [
                    { reportId: 'r1', filename: 'a.pdf', date: '01 Oct', value: 7.2, valueBadge: '7.2 %', status: 'red' },
                    { reportId: 'r2', filename: 'b.pdf', date: '16 Dec', value: 6.1, valueBadge: '6.1 %', status: 'yellow' },
                  ],
                },
              ],
            }),
            { status: 200 }
          )
        );
      })
    );

    render(
      <HistorySheet
        open={true}
        user={{ id: 'u1', username: 'senior1', displayName: 'Senior One' }}
        language="en"
        onClose={vi.fn()}
        onOpenReport={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /Health Trends/i }));
    await waitFor(() => {
      expect(screen.getByRole('img', { name: /HbA1c trend chart/i })).toBeInTheDocument();
      expect(screen.getByText('6.1 %')).toBeInTheDocument();
    });
  });
});
