import Link from 'next/link';
export default function NotFound() {
  return (
    <main className="session-state">
      <h1>Страница не найдена</h1>
      <p>Проверьте адрес или вернитесь в рабочее пространство.</p>
      <Link className="ui-button ui-button-secondary" href="/">
        На главную
      </Link>
    </main>
  );
}
