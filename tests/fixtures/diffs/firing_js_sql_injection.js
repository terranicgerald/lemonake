async function findByEmail(email) {
  const q = `SELECT * FROM users WHERE email = '${email}'`;
  const [rows] = await pool.query(q);
  return rows[0];
}
