const express = require("express");

const router = express.Router();

router.get("/health", (req, res) => res.json({ ok: true }));

router.post("/items", requireAuth, async (req, res) => {
  const item = await db.item.create({
    data: { name: req.body.name, ownerId: req.user.id },
  });
  res.status(201).json(item);
});

module.exports = router;
