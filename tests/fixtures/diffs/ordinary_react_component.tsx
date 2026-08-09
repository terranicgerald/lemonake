export function UserCard({ user, onSelect }: Props) {
  const [expanded, setExpanded] = useState(false);
  const label = user.displayName || user.email;

  return (
    <div className="card" onClick={() => onSelect(user.id)}>
      <h3>{label}</h3>
      {expanded && <p className="bio">{user.bio}</p>}
      <button onClick={() => setExpanded(!expanded)}>
        {expanded ? "Less" : "More"}
      </button>
    </div>
  );
}
