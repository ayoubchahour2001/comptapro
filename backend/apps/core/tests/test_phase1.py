"""
Tests de recette Phase 1 — reprennent les critères §31 du cahier des charges :
multi-sociétés, exercices, plan comptable, permissions, historique.
"""
import datetime

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.chart.models import Account, ReferenceAccount
from apps.companies.models import Company, Membership
from apps.fiscal.models import FiscalYear


class Base(TestCase):
    password = "Mot-De-Passe-Solide-42"

    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password=self.password)
        self.compta = User.objects.create_user("compta", password=self.password)
        self.lecteur = User.objects.create_user("lecteur", password=self.password)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.a = self.create_company("Société A", longueur_comptes=8)
        self.b = self.create_company("Société B")
        Membership.objects.create(user=self.compta, company=self.a, role="comptable")
        Membership.objects.create(user=self.lecteur, company=self.a, role="consultation")

    def create_company(self, name, **extra):
        r = self.client.post("/api/companies/", {"raison_sociale": name, "premier_exercice": 2026,
                                                 "initialiser_plan": True, "identifiant_fiscal": "1000001", **extra}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return Company.objects.get(pk=r.data["id"])

    def as_user(self, user, company):
        c = APIClient()
        c.force_authenticate(user)
        c.credentials(HTTP_X_COMPANY_ID=str(company.pk))
        return c


class MultiSocietesTests(Base):
    def test_creation_initialise_plan_et_exercice(self):
        self.assertTrue(ReferenceAccount.objects.filter(numero="3421").exists())
        self.assertTrue(Account.objects.filter(company=self.a, numero="34210000").exists())
        self.assertTrue(Account.objects.filter(company=self.b, numero="3421").exists())
        fy = FiscalYear.objects.get(company=self.a, code="2026")
        self.assertEqual(fy.periods.count(), 12)
        self.assertEqual(fy.periods.first().libelle, "Janvier 2026")

    def test_isolation_entre_societes(self):
        c = self.as_user(self.compta, self.b)
        r = c.get("/api/accounts/")
        self.assertEqual(r.status_code, 403)  # pas affecté à la société B
        # Accès à un compte de B en passant la société A dans l'en-tête → introuvable
        compte_b = Account.objects.filter(company=self.b).first()
        c = self.as_user(self.compta, self.a)
        self.assertEqual(c.get(f"/api/accounts/{compte_b.pk}/").status_code, 404)
        # La liste de A ne contient que des comptes de A
        r = c.get("/api/accounts/?page_size=1000")
        ids = {row["id"] for row in r.data["results"]}
        self.assertEqual(ids, set(Account.objects.filter(company=self.a).values_list("id", flat=True)))

    def test_societe_forcee_a_la_creation(self):
        c = self.as_user(self.compta, self.a)
        r = c.post("/api/accounts/", {"numero": "61259000", "libelle": "Test", "company": self.b.pk},
                   format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Account.objects.get(pk=r.data["id"]).company, self.a)

    def test_liste_des_societes_limitee(self):
        c = APIClient()
        c.force_authenticate(self.compta)
        names = [s["raison_sociale"] for s in c.get("/api/companies/").data["results"]]
        self.assertEqual(names, ["Société A"])
        self.assertEqual(c.get(f"/api/companies/{self.b.pk}/").status_code, 404)

    def test_en_tete_manquant(self):
        c = APIClient()
        c.force_authenticate(self.compta)
        self.assertEqual(c.get("/api/accounts/").status_code, 400)


class ExercicesTests(Base):
    def setUp(self):
        super().setUp()
        self.c = self.as_user(self.admin, self.a)

    def test_chevauchement_refuse(self):
        r = self.c.post("/api/fiscal-years/", {"code": "X", "date_debut": "2026-06-01",
                                                "date_fin": "2027-05-31"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("date_debut", r.data)

    def test_duree_maximale(self):
        r = self.c.post("/api/fiscal-years/", {"code": "2027", "date_debut": "2027-01-01",
                                                "date_fin": "2029-06-30"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_cloture_chronologique_et_reouverture(self):
        r = self.c.post("/api/fiscal-years/", {"code": "2027", "date_debut": "2027-01-01",
                                                "date_fin": "2027-12-31"}, format="json")
        fy27 = r.data["id"]
        fy26 = FiscalYear.objects.get(company=self.a, code="2026").pk
        # 2027 ne peut pas être clôturé avant 2026
        self.assertEqual(self.c.post(f"/api/fiscal-years/{fy27}/cloturer/").status_code, 400)
        self.assertEqual(self.c.post(f"/api/fiscal-years/{fy26}/cloturer/").status_code, 200)
        self.assertEqual(self.c.post(f"/api/fiscal-years/{fy27}/cloturer/").status_code, 200)
        # Exercice clôturé non modifiable
        r = self.c.patch(f"/api/fiscal-years/{fy26}/", {"libelle": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        # Réouverture : motif obligatoire, ordre inverse
        self.assertEqual(self.c.post(f"/api/fiscal-years/{fy27}/rouvrir/", {"motif": "court"}).status_code, 400)
        r = self.c.post(f"/api/fiscal-years/{fy26}/rouvrir/", {"motif": "Correction demandée par l'expert"})
        self.assertEqual(r.status_code, 400)
        r = self.c.post(f"/api/fiscal-years/{fy27}/rouvrir/", {"motif": "Correction demandée par l'expert"})
        self.assertEqual(r.status_code, 200)
        log = AuditLog.objects.filter(company=self.a, action="exercice.reouverture").get()
        self.assertEqual(log.reason, "Correction demandée par l'expert")
        self.assertEqual(log.username, "admin")

    def test_reouverture_reservee(self):
        fy = FiscalYear.objects.get(company=self.a, code="2026")
        self.c.post(f"/api/fiscal-years/{fy.pk}/cloturer/")
        Membership.objects.filter(user=self.compta, company=self.a).update(role="responsable")
        c = self.as_user(self.compta, self.a)
        r = c.post(f"/api/fiscal-years/{fy.pk}/rouvrir/", {"motif": "Je veux corriger une écriture"})
        self.assertEqual(r.status_code, 403)

    def test_suggestion(self):
        r = self.c.get("/api/fiscal-years/suggestion/")
        self.assertEqual(r.data["code"], "2027")
        self.assertEqual(r.data["date_debut"], datetime.date(2027, 1, 1))


class PlanComptableTests(Base):
    def test_longueur_imposee(self):
        c = self.as_user(self.compta, self.a)
        r = c.post("/api/accounts/", {"numero": "6125", "libelle": "Eau"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("8 chiffres", str(r.data["numero"]))
        r = c.post("/api/accounts/", {"numero": "61251200", "libelle": "Eau"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["classe"], "6")

    def test_doublon_refuse(self):
        c = self.as_user(self.compta, self.a)
        r = c.post("/api/accounts/", {"numero": "34210000", "libelle": "x"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_auxiliaire_sur_collectif(self):
        c = self.as_user(self.compta, self.a)
        clients = Account.objects.get(company=self.a, numero="34210000")
        banque = Account.objects.get(company=self.a, numero="51410000")
        r = c.post("/api/accounts/", {"numero": "c0001", "libelle": "Client A", "type_compte": "auxiliaire",
                                      "compte_collectif": banque.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/accounts/", {"numero": "c0001", "libelle": "Client A", "type_compte": "auxiliaire",
                                      "compte_collectif": clients.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data["numero"], "C0001")
        self.assertEqual(r.data["classe"], "3")
        # collectif d'une autre société refusé
        clients_b = Account.objects.get(company=self.b, numero="3421")
        r = c.post("/api/accounts/", {"numero": "C0002", "libelle": "x", "type_compte": "auxiliaire",
                                      "compte_collectif": clients_b.pk}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_desactivation(self):
        admin = self.as_user(self.admin, self.a)
        clients = Account.objects.get(company=self.a, numero="34210000")
        Account.objects.create(company=self.a, numero="C1", libelle="x", type_compte="auxiliaire",
                               compte_collectif=clients)
        self.assertEqual(admin.post(f"/api/accounts/{clients.pk}/desactiver/").status_code, 400)
        compte = Account.objects.get(company=self.a, numero="61450000")
        self.assertEqual(admin.post(f"/api/accounts/{compte.pk}/desactiver/").status_code, 200)
        compte.refresh_from_db()
        self.assertFalse(compte.est_actif)
        # le comptable n'a pas le droit de désactiver
        c = self.as_user(self.compta, self.a)
        self.assertEqual(c.post(f"/api/accounts/{compte.pk}/reactiver/").status_code, 403)

    def test_recherche(self):
        c = self.as_user(self.lecteur, self.a)
        r = c.get("/api/accounts/?q=3421")
        self.assertTrue(all(row["numero"].startswith("3421") for row in r.data["results"]))
        r = c.get("/api/accounts/?q=caisses")
        self.assertIn("51610000", [row["numero"] for row in r.data["results"]])


class PermissionsEtHistoriqueTests(Base):
    def test_consultation_seule(self):
        c = self.as_user(self.lecteur, self.a)
        self.assertEqual(c.get("/api/accounts/").status_code, 200)
        self.assertEqual(c.post("/api/accounts/", {"numero": "61259000", "libelle": "x"}).status_code, 403)
        self.assertEqual(c.post("/api/fiscal-years/", {}).status_code, 403)
        self.assertEqual(c.get("/api/audit-logs/").status_code, 403)
        self.assertEqual(c.patch(f"/api/companies/{self.a.pk}/", {"ville": "Fès"}).status_code, 403)

    def test_permission_ajoutee_individuellement(self):
        m = Membership.objects.get(user=self.lecteur, company=self.a)
        m.extra_permissions = ["historique.consulter"]
        m.save()
        c = self.as_user(self.lecteur, self.a)
        self.assertEqual(c.get("/api/audit-logs/").status_code, 200)

    def test_permission_retiree(self):
        m = Membership.objects.get(user=self.compta, company=self.a)
        m.revoked_permissions = ["plan.creer"]
        m.save()
        c = self.as_user(self.compta, self.a)
        self.assertEqual(c.post("/api/accounts/", {"numero": "61259000", "libelle": "x"}).status_code, 403)

    def test_gestion_membres_par_admin_societe(self):
        boss = User.objects.create_user("boss", password=self.password)
        Membership.objects.create(user=boss, company=self.a, role="admin_societe")
        c = self.as_user(boss, self.a)
        r = c.post("/api/members/creer-utilisateur/", {"username": "nouveau", "password": self.password,
                                                         "role": "comptable"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(User.objects.get(username="nouveau").must_change_password)
        mine = Membership.objects.get(user=boss, company=self.a)
        self.assertEqual(c.patch(f"/api/members/{mine.pk}/", {"role": "comptable"}).status_code, 400)
        # ne peut pas gérer une société où il n'est pas
        c2 = self.as_user(boss, self.b)
        self.assertEqual(c2.get("/api/members/").status_code, 403)

    def test_historique_modification(self):
        c = self.as_user(self.compta, self.a)
        compte = Account.objects.get(company=self.a, numero="61450000")
        c.patch(f"/api/accounts/{compte.pk}/", {"libelle": "Télécom"}, format="json")
        log = AuditLog.objects.get(action="compte.modification")
        self.assertEqual(log.company, self.a)
        self.assertEqual(log.old_values, {"libelle": "Frais postaux et frais de télécommunications"})
        self.assertEqual(log.new_values, {"libelle": "Télécom"})
        with self.assertRaises(RuntimeError):
            log.delete()


class AuthTests(TestCase):
    def test_connexion_et_me(self):
        User.objects.create_user("u", password="Mot-De-Passe-Solide-42")
        c = APIClient(enforce_csrf_checks=True)
        token = c.get("/api/auth/csrf/").data["csrfToken"]
        r = c.post("/api/auth/login/", {"username": "u", "password": "mauvais"}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/auth/login/", {"username": "u", "password": "Mot-De-Passe-Solide-42"},
                   HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 200)
        token = c.cookies["csrftoken"].value
        self.assertEqual(c.get("/api/auth/me/").data["username"], "u")
        self.assertEqual(AuditLog.objects.filter(action="connexion_echec").count(), 1)
        u = User.objects.get(username="u")
        self.assertTrue(u.password.startswith("argon2"))
        # Requête modifiante sans jeton CSRF refusée
        self.assertEqual(c.post("/api/auth/logout/").status_code, 403)
        self.assertEqual(c.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=token).status_code, 204)
        self.assertEqual(c.get("/api/auth/me/").status_code, 403)
