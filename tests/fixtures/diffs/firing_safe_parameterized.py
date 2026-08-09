def search_posts(term):
    cur = conn.cursor()
    cur.execute("SELECT * FROM posts WHERE title LIKE %s", ("%" + term + "%",))
    return cur.fetchall()
