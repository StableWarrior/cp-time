'use client';
import { useState } from 'react';
import { Download } from 'lucide-react';
import { api, ApiError, type components } from '@cp-time/api-client';
import { useOnline } from '@cp-time/shared/session';
import { Button, toast } from '@cp-time/ui';

export function ExportButton({
  body,
  label,
  disabled = false,
  variant = 'primary',
}: {
  body: components['schemas']['ExportQuery'];
  label: string;
  disabled?: boolean;
  variant?: 'primary' | 'secondary';
}) {
  const online = useOnline();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      const { data, response } = await api.POST('/api/v1/reports/export-xlsx/', {
        body,
        parseAs: 'blob',
      });
      if (!data) throw new Error('Файл не получен. Повторите выгрузку.');
      const disposition = response.headers.get('Content-Disposition') || '';
      const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      const name = encodedName
        ? decodeURIComponent(encodedName)
        : disposition.match(/filename="([^"]+)"/)?.[1] || 'cp-time-report.xlsx';
      const url = URL.createObjectURL(data);
      const link = document.createElement('a');
      link.href = url;
      link.download = name;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
      toast.success('Файл XLSX сформирован');
    } catch (cause) {
      setError(cause instanceof Error ? cause : new Error('Не удалось выгрузить файл.'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="report-export">
      <Button
        variant={variant}
        disabled={disabled || !online || busy}
        loading={busy}
        onClick={() => void download()}
      >
        <Download size={16} />
        {label}
      </Button>
      {error && (
        <p role="alert" className="report-export-error">
          {error instanceof TypeError
            ? 'Нет связи с сервером. Повторите выгрузку после подключения.'
            : error.message}
          {error instanceof ApiError && error.correlationId && (
            <small>Код обращения: {error.correlationId}</small>
          )}
        </p>
      )}
    </div>
  );
}
