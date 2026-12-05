import { Card } from '../components/ui.jsx'

export default function Placeholder({ title, items }) {
  return (
    <div className="page">
      <div className="page-head"><h1>{title}</h1></div>
      {items.length > 0 && (
        <Card title="Parça 2'de gelecek">
          <ul className="plain">
            {items.map((i) => <li key={i}>{i}</li>)}
          </ul>
        </Card>
      )}
    </div>
  )
}
