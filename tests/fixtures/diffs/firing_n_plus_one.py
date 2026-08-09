def render_feed(request):
    posts = Post.objects.filter(published=True)
    rows = []
    for post in posts:
        author = User.objects.get(id=post.author_id)
        rows.append({"title": post.title, "author": author.name})
    return rows
