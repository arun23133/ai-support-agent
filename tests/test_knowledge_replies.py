import unittest

from ai_support_agent.demo_data import demo_articles
from ai_support_agent.errors import ValidationError
from ai_support_agent.knowledge import KnowledgeBase, tokenize
from ai_support_agent.models import Article, Ticket
from ai_support_agent.replies import suggest_reply


class TestKnowledgeBase(unittest.TestCase):
    def setUp(self):
        self.kb = KnowledgeBase(demo_articles())

    def test_tokenize_removes_stopwords(self):
        self.assertEqual(tokenize("How do I reset my password?"),
                         ["reset", "password"])

    def test_refund_query_finds_billing_article(self):
        hits = self.kb.search("charged twice refund invoice")
        self.assertTrue(hits)
        self.assertEqual(hits[0].article.category, "billing")

    def test_password_query_finds_account_article(self):
        hits = self.kb.search("forgot password locked out login")
        self.assertEqual(hits[0].article.category, "account")

    def test_scores_are_ranked_descending(self):
        hits = self.kb.search("api timeout webhook error", top_k=4)
        scores = [h.score for h in hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_category_filter(self):
        hits = self.kb.search("password refund delivery", category="shipping")
        self.assertTrue(all(h.article.category == "shipping" for h in hits))

    def test_top_k_respected(self):
        self.assertLessEqual(len(self.kb.search("password", top_k=1)), 1)

    def test_no_match_returns_empty(self):
        self.assertEqual(self.kb.search("quantum entanglement zebra"), [])

    def test_empty_query_rejected(self):
        with self.assertRaises(ValidationError):
            self.kb.search("  ")

    def test_adding_article_updates_index(self):
        self.kb.add(Article(title="Exporting reports", category="technical",
                            body="Export CSV reports from Settings > Reports."))
        hits = self.kb.search("export csv reports")
        self.assertEqual(hits[0].article.title, "Exporting reports")


class TestSuggestedReplies(unittest.TestCase):
    def setUp(self):
        self.kb = KnowledgeBase(demo_articles())

    def ticket(self, **overrides):
        data = {"subject": "Charged twice",
                "body": "I was charged twice and want a refund",
                "customer_email": "user@example.com",
                "customer_name": "Jamie Lee", "category": "billing"}
        data.update(overrides)
        return Ticket(**data)

    def test_reply_cites_article_and_greets_by_name(self):
        reply = suggest_reply(self.ticket(), self.kb, agent_name="Arun")
        self.assertIn("Hi Jamie,", reply.body)
        self.assertIn("Refunds and duplicate charges", reply.body)
        self.assertTrue(reply.cited_article_ids)
        self.assertGreater(reply.confidence, 0.5)

    def test_no_kb_match_flags_human_handoff(self):
        reply = suggest_reply(
            self.ticket(subject="Zebra question", body="Quantum zebra entanglement?",
                        category="general"),
            self.kb)
        self.assertTrue(reply.needs_human)
        self.assertEqual(reply.cited_article_ids, [])

    def test_angry_customer_gets_empathy_opener(self):
        reply = suggest_reply(
            self.ticket(body="This is terrible and frustrating, charged twice, "
                             "refund my invoice now, worst billing ever"),
            self.kb)
        self.assertIn("frustrating", reply.body.lower())


if __name__ == "__main__":
    unittest.main()
