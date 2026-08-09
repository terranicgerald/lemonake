def search_posts(term):
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM posts WHERE title LIKE '%{term}%'")
    return cur.fetchall()
