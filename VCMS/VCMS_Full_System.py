"""PawVet VCMS Full System v1.2 — tested separate personal-project edition.
Based on the user's original five-tab Tkinter prototype. No external packages.

Run: python3 VCMS_Full_System_v1_2.py
Optional: --data-dir /path/to/clinic
The default VCMS_Data_v1_2 directory contains data/clinic_records.json, reports/ and receipts/.
A new default directory is populated with fictional records once; existing data is never reseeded.
Use --empty or --data-dir to start with a separate empty clinic.
Use one application instance at a time. This local demonstration has no authentication,
encryption, network sharing, backups or clinical/production certification. Use fictitious data.
Receipts are saved as text files (not sent to a physical printer). Existing submission
prototype and proposal are unchanged. This separate edition uses AI-assisted development.
"""
import json
import os
import re
import uuid
import tempfile
import tkinter as tk
from copy import deepcopy
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog

# ---------- Persistent clinic records and business logic ----------
SERVICES = {"General Consultation": 5000, "Vaccination": 6000,
            "Minor Treatment": 10000, "Follow-up Consultation": 3000}
VETS = ("Dr. Lee (Surgery)", "Dr. Wong (General)", "Dr. Tan (Feline)")
SLOTS = ("09:00 AM", "09:30 AM", "10:00 AM", "10:30 AM", "11:00 AM")
WAITING = ("Scheduled", "Checked-In")
ACTIVE = ("Scheduled", "Checked-In", "In Treatment")


def timestamp():
    return datetime.now().isoformat(timespec="microseconds")


def date_string(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
        if parsed.strftime("%Y-%m-%d") != value:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Enter a valid date in YYYY-MM-DD format.")
    return value


def identifier(value):
    value = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,39}", value):
        raise ValueError("IDs must contain 1–40 letters, digits, underscores or hyphens.")
    return value


def whole(value, name, minimum=0):
    try:
        number = int(value)
        if isinstance(value, bool) or (not isinstance(value, str) and value != number):
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise ValueError(f"{name} must be a whole number.")
    if number < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return number


def cents(value):
    try:
        amount = Decimal(str(value).strip())
        if not amount.is_finite() or amount < 0 or amount > Decimal("999999999.99"):
            raise ValueError
        rounded = amount.quantize(Decimal("0.01"))
        if amount != rounded:
            raise ValueError
        return int(rounded * 100)
    except (InvalidOperation, ValueError):
        raise ValueError("Enter a non-negative monetary amount with at most two decimal places.")


def rm(value):
    return f"{Decimal(value) / 100:.2f}"


def atomic_text(path, content):
    """Write to a temporary sibling, then atomically replace the target."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def transaction(method):
    """Commit a complete operation or restore the prior in-memory snapshot."""
    @wraps(method)
    def run(self, *args, **kwargs):
        previous = deepcopy(self.data)
        try:
            result = method(self, *args, **kwargs)
            self.save()
            return result
        except Exception:
            self.data = previous
            raise
    return run


class ClinicStore:
    """Single-user, local JSON-backed model. Monetary amounts are integer sen."""
    def __init__(self, directory):
        self.directory = Path(directory)
        self.path = self.directory / "data" / "clinic_records.json"
        if self.path.exists():
            with self.path.open(encoding="utf-8") as f:
                self.data = json.load(f)
            required = {"version", "owners", "pets", "appointments", "treatments",
                        "inventory", "bills", "payments", "counters"}
            if not isinstance(self.data, dict) or self.data.get("version") != 1 or not required <= self.data.keys():
                raise ValueError("Unsupported or incomplete clinic data. Existing file was not changed.")
            for key in required - {"version"}:
                if not isinstance(self.data[key], dict):
                    raise ValueError("Invalid clinic data. Existing file was not changed.")
        else:
            self.data = {"version": 1, "owners": {}, "pets": {}, "appointments": {},
                         "treatments": {}, "inventory": {}, "bills": {}, "payments": {},
                         "counters": {"APP": 203, "BILL": 1, "RCP": 8001}}
            self.save()

    def save(self):
        atomic_text(self.path, json.dumps(self.data, indent=2, ensure_ascii=False, allow_nan=False) + "\n")

    def next_id(self, prefix):
        count = self.data["counters"][prefix]
        self.data["counters"][prefix] = count + 1
        return f"{prefix}-{count:04d}" if prefix == "BILL" else f"{prefix}-{count}"

    @staticmethod
    def owner_record(owner_id, name, phone, membership):
        owner_id, name, phone = identifier(owner_id), name.strip(), phone.strip()
        if not name:
            raise ValueError("Owner name is required.")
        if not re.fullmatch(r"[+0-9() -]{7,25}", phone) or not 7 <= sum(c.isdigit() for c in phone) <= 15:
            raise ValueError("Enter a valid contact number with 7–15 digits.")
        if membership not in ("Member", "Non-Member"):
            raise ValueError("Select a membership status.")
        return {"id": owner_id, "name": name, "phone": phone, "membership": membership}

    @transaction
    def update_owner(self, owner_id, name, phone, membership):
        owner = self.owner_record(owner_id, name, phone, membership)
        if owner["id"] not in self.data["owners"]:
            raise ValueError("Search for an existing owner before updating.")
        self.data["owners"][owner["id"]] = owner
        return owner

    @transaction
    def register(self, owner_id, name, phone, membership, pet_id, pet_name,
                 species, age, history, update=False):
        owner = self.owner_record(owner_id, name, phone, membership)
        owner_id, pet_id = owner["id"], identifier(pet_id)
        pet_name = pet_name.strip()
        if not pet_name or not species:
            raise ValueError("Pet name and species are required.")
        age = whole(age, "Age")
        owners, pets = self.data["owners"], self.data["pets"]
        pet = {"id": pet_id, "owner_id": owner_id, "name": pet_name,
               "species": species, "age": age, "history": history.strip()}
        if update:
            if pet_id not in pets or owner_id not in owners:
                raise ValueError("Search for the existing pet and owner before updating.")
            if pets[pet_id]["owner_id"] != owner_id:
                raise ValueError("Changing a pet's owner is not supported by this form.")
        else:
            if pet_id in pets:
                raise ValueError("Pet ID already exists. Use Search / Update Existing.")
            if owner_id in owners and owners[owner_id] != owner:
                raise ValueError("Owner ID already exists with different details. Search the owner first.")
        owners[owner_id] = owner
        pets[pet_id] = pet
        return pet

    def next_registration_id(self, prefix):
        """Suggest the next unused numeric ID without reserving or altering records."""
        collection, first = {"OWN": ("owners", 501), "PET": ("pets", 101)}[prefix]
        records = self.data[collection]
        numbers = [int(k.split("-", 1)[1]) for k in records
                   if re.fullmatch(prefix + r"-[0-9]+", k)]
        return f"{prefix}-{max([first - 1] + numbers) + 1}"

    def available_vets(self, date, slot, exclude=None):
        return [vet for vet in VETS if not any(
            a["id"] != exclude and a["vet"] == vet and a["date"] == date
            and a["slot"] == slot and a["status"] in ACTIVE
            for a in self.data["appointments"].values())]

    def available_slots(self, date, exclude=None):
        return [s for s in SLOTS if self.available_vets(date, s, exclude)]

    def _booking_fields(self, pet_id, date, slot, service, vet, exclude=None):
        pet_id = identifier(pet_id)
        if pet_id not in self.data["pets"]:
            raise ValueError("Register or search for the pet before booking.")
        date_string(date)
        if service not in SERVICES or vet not in VETS or slot not in SLOTS:
            raise ValueError("Select a valid service, veterinarian and 30-minute slot.")
        if vet not in self.available_vets(date, slot, exclude):
            raise ValueError("This veterinarian already has an active appointment in the selected slot.")
        if any(a["id"] != exclude and a["pet_id"] == pet_id and a["date"] == date
               and a["slot"] == slot and a["status"] in ACTIVE
               for a in self.data["appointments"].values()):
            raise ValueError("This pet already has an active appointment in the selected slot.")
        return pet_id

    @transaction
    def book(self, pet_id, date, slot, service, vet, emergency=False):
        if emergency:
            pet_id = identifier(pet_id)
            if pet_id not in self.data["pets"] or service not in SERVICES:
                raise ValueError("Register the pet and select a valid service.")
            if any(a["pet_id"] == pet_id and a["status"] in ("Checked-In", "In Treatment")
                   for a in self.data["appointments"].values()):
                raise ValueError("This pet already has an active waiting/treatment record.")
            date, slot, vet = date_string(date), "", ""
            if date != datetime.now().date().isoformat():
                raise ValueError("Emergency walk-ins must use today's date.")

            status = "Checked-In"
        else:
            pet_id = self._booking_fields(pet_id, date, slot, service, vet)
            status = "Scheduled"
        app_id = self.next_id("APP")
        row = {"id": app_id, "pet_id": pet_id, "date": date, "slot": slot,
               "service": service, "vet": vet, "emergency": bool(emergency),
               "status": status, "created_at": timestamp(),
               "arrival_at": timestamp() if emergency else None,
               "completed_at": None}
        self.data["appointments"][app_id] = row
        return row

    @transaction
    def reschedule(self, app_id, date, slot, service, vet):
        a = self.data["appointments"][app_id]
        if a["status"] not in WAITING or a["emergency"]:
            raise ValueError("Only scheduled or checked-in normal appointments may be rescheduled.")
        self._booking_fields(a["pet_id"], date, slot, service, vet, app_id)
        a.update(date=date, slot=slot, service=service, vet=vet, status="Scheduled", arrival_at=None)
        return a

    def queue(self, date):
        rows = [a for a in self.data["appointments"].values()
                if a["date"] <= date and a["status"] == "Checked-In"]
        return sorted(rows, key=lambda a: (0, a["arrival_at"], a["id"]) if a["emergency"]
                      else (1, a["date"] + " " + datetime.strptime(a["slot"], "%I:%M %p").strftime("%H:%M"), a["id"]))

    def busy_vets(self):
        return {a["vet"] for a in self.data["appointments"].values() if a["status"] == "In Treatment"}

    @transaction
    def set_status(self, app_id, status, veterinarian=None, notes=""):
        a = self.data["appointments"][app_id]
        current = a["status"]
        today = datetime.now().date().isoformat()
        if status == "Checked-In" and current == "Scheduled":
            if a["date"] > today:
                raise ValueError("Cannot check in a future appointment.")
            if any(other["id"] != app_id and other["pet_id"] == a["pet_id"]
                   and other["status"] in ("Checked-In", "In Treatment")
                   for other in self.data["appointments"].values()):
                raise ValueError("This pet already has an active waiting/treatment record.")
            a["arrival_at"] = timestamp()
        elif status == "Cancelled" and current in WAITING:
            pass
        elif status == "In Treatment" and current == "Checked-In":
            queue = self.queue(today)
            if not queue or queue[0]["id"] != app_id:
                raise ValueError("Start the first waiting patient in priority order (emergency arrivals first).")
            chosen = veterinarian if a["emergency"] else a["vet"]
            if chosen not in VETS or chosen in self.busy_vets():
                raise ValueError("Select a free veterinarian. Ongoing treatments cannot be interrupted.")
            a["vet"] = chosen
            a["treatment_started_at"] = timestamp()
            pet = self.data["pets"][a["pet_id"]]
            owner = self.data["owners"][pet["owner_id"]]
            self.data["bills"][app_id] = {
                "id": self.next_id("BILL"), "app_id": app_id, "pet_id": a["pet_id"],
                "service": a["service"], "service_cents": SERVICES[a["service"]],
                "surcharge_cents": 8000 if a["emergency"] else 0,
                "discount_cents": SERVICES[a["service"]] // 10 if owner["membership"] == "Member" else 0,
                "created_at": timestamp(), "items": []}
        elif status == "Completed" and current == "In Treatment":
            a["completed_at"] = timestamp()
            self.data["treatments"][app_id] = {"app_id": app_id, "pet_id": a["pet_id"],
                "vet": a["vet"], "service": a["service"], "notes": notes.strip(),
                "completed_at": a["completed_at"]}
            if notes.strip():
                pet = self.data["pets"][a["pet_id"]]
                pet["history"] = (pet["history"] + "\n" + today + ": " + notes.strip()).strip()
        else:
            raise ValueError(f"Cannot change status from {current} to {status}.")
        a["status"] = status
        return a

    @transaction
    def save_medicine(self, med_id, name, price, stock, minimum):
        med_id = identifier(med_id)
        if not name.strip():
            raise ValueError("Medicine name is required.")
        self.data["inventory"][med_id] = {"id": med_id, "name": name.strip(),
            "price": cents(price), "stock": whole(stock, "Stock"),
            "minimum": whole(minimum, "Minimum stock")}
        return self.data["inventory"][med_id]

    def bill_totals(self, app_id, through=None):
        b = self.data["bills"][app_id]
        medicine = sum(i["unit_price"] * i["quantity"] for i in b["items"]
                       if through is None or i["added_at"][:10] <= through)
        total = b["service_cents"] + b["surcharge_cents"] + medicine - b["discount_cents"]
        paid = sum(p["amount"] for p in self.data["payments"].values() if p["app_id"] == app_id
                   and (through is None or p["date"] <= through))
        balance = total - paid
        return {"medicine": medicine, "total": total, "paid": paid, "balance": balance,
                "status": "Paid" if balance == 0 else "Partially Paid" if paid else "Unpaid"}

    @transaction
    def dispense(self, app_id, med_id, quantity):
        b = self.data["bills"].get(app_id)
        if not b or self.data["appointments"][app_id]["status"] not in ("In Treatment", "Completed"):
            raise ValueError("Select a treatment or completed appointment to bill.")
        if self.bill_totals(app_id)["paid"]:
            raise ValueError("Billing items are locked after the first payment.")
        med = self.data["inventory"].get(identifier(med_id))
        if not med:
            raise ValueError("Select an existing medicine.")
        quantity = whole(quantity, "Quantity", 1)
        if quantity > med["stock"]:
            raise ValueError(f"Only {med['stock']} unit(s) available. Revise the quantity or select another medicine.")
        med["stock"] -= quantity
        b["items"].append({"med_id": med["id"], "name": med["name"], "quantity": quantity,
                           "unit_price": med["price"], "added_at": timestamp()})
        return quantity * med["price"]

    @transaction
    def pay(self, app_id, amount):
        if app_id not in self.data["bills"] or self.data["appointments"][app_id]["status"] != "Completed":
            raise ValueError("Complete treatment before accepting payment.")
        amount = cents(amount)
        totals = self.bill_totals(app_id)
        if amount <= 0 or amount > totals["balance"]:
            raise ValueError(f"Payment must be greater than zero and no more than RM {rm(totals['balance'])}.")
        b = self.data["bills"][app_id]
        receipt_id = self.next_id("RCP")
        now = timestamp()
        remaining = totals["balance"] - amount
        p = {"id": receipt_id, "app_id": app_id, "bill_id": b["id"], "pet_id": b["pet_id"],
             "date": now[:10], "timestamp": now, "amount": amount, "total": totals["total"],
             "total_paid": totals["paid"] + amount, "balance": remaining,
             "status": "Paid" if remaining == 0 else "Partially Paid",
             "service": b["service"], "service_cents": b["service_cents"],
             "surcharge_cents": b["surcharge_cents"], "discount_cents": b["discount_cents"],
             "items": deepcopy(b["items"])}
        self.data["payments"][receipt_id] = p
        return p

    def receipt_text(self, receipt_id):
        p = self.data["payments"][receipt_id]
        lines = ["="*42, "         PAWVET VETERINARY CENTRE", "             PAYMENT RECEIPT",
                 "="*42, f"Receipt No : {p['id']}", f"Date       : {p['date']}",
                 f"Pet ID     : {p['pet_id']}", f"Bill / App : {p['bill_id']} / {p['app_id']}",
                 "-"*42, "Services Provided", f"{p['service']}: RM {rm(p['service_cents'])}"]
        if p["surcharge_cents"]:
            lines.append(f"Emergency Surcharge: RM {rm(p['surcharge_cents'])}")
        for item in p["items"]:
            lines.append(f"{item['name']} x{item['quantity']}: RM {rm(item['unit_price'] * item['quantity'])}")
        lines += [f"Membership Discount: -RM {rm(p['discount_cents'])}", "-"*42,
                  f"Total Bill          : RM {rm(p['total'])}", f"Payment Received    : RM {rm(p['amount'])}",
                  f"Total Paid to Date  : RM {rm(p['total_paid'])}", f"Outstanding Balance : RM {rm(p['balance'])}",
                  f"Bill Status         : {p['status']}", "="*42, "     Thank you for choosing PawVet!"]
        return "\n".join(lines) + "\n"

    def export_receipt(self, receipt_id):
        path = self.directory / "receipts" / (receipt_id + ".txt")
        atomic_text(path, self.receipt_text(receipt_id))
        return path

    def daily_report(self, date):
        date_string(date)
        apps = self.data["appointments"].values()
        return {"completed": sum(a["status"] == "Completed" and a["completed_at"][:10] == date for a in apps),
                "emergencies": sum(a["emergency"] and a["arrival_at"][:10] == date for a in apps),
                "treatments": sum(t["completed_at"][:10] == date for t in self.data["treatments"].values()),
                "payments": sum(p["amount"] for p in self.data["payments"].values() if p["date"] == date),
                "outstanding": sum(self.bill_totals(aid, date)["balance"] for aid,b in self.data["bills"].items()
                                   if b["created_at"][:10] <= date)}

    def export_report(self, date):
        r = self.daily_report(date)
        payload = (f"PAWVET VETERINARY CENTRE\nDAILY SUMMARY REPORT\nDate: {date}\n" + "="*42
                   + f"\nCompleted appointments: {r['completed']}\nEmergency arrivals: {r['emergencies']}"
                   + f"\nCompleted treatments: {r['treatments']}\nPayments collected: RM {rm(r['payments'])}"
                   + f"\nOutstanding balances (end of selected date): RM {rm(r['outstanding'])}\n")
        path = self.directory / "reports" / f"daily_report_{date}.txt"
        atomic_text(path, payload)
        return path


# ---------- Colour palette & font (change here to re-theme the whole app) ----------
FONT = "Segoe UI"
BG = "#f4f6f9"        # window background
NAVY = "#1a365d"      # header, table headings
BLUE = "#2b6cb0"      # primary accent
ORANGE = "#dd6b20"    # booking / warning accent
GREEN = "#276749"     # payment / success
RED = "#c53030"       # emergency / danger
GREY = "#718096"      # secondary buttons
TEXT = "#2d3748"      # normal text
BORDER = "#cbd5e0"    # panel outlines


def populate_demo(s):
    """Populate a NEW clinic using the same methods as normal user operations."""
    if any(s.data[key] for key in ("owners", "pets", "appointments", "treatments", "inventory", "bills", "payments")):
        raise ValueError("Demo data cannot be added to a nonempty clinic.")
    today=datetime.now().date().isoformat()
    demo_names=['Rex','Milo','Luna','Bella','Coco','Max','Nala','Charlie','Snowy','Oreo','Lucky','Simba','Mochi','Kiwi','Biscuit','Pepper']
    for i,name in enumerate(demo_names):
        owner=i//2+501
        s.register(f'OWN-{owner}', 'Tan Ah Kow' if owner==501 else f'Demo Owner {owner}',
            f'000000{owner:04d}', 'Member' if owner%2 else 'Non-Member',
            f'PET-{101+i}',name,'Dog' if i%2==0 else 'Cat',str(4 if i==0 else 2+i%5),'Fictional demo record; not a clinical recommendation.')
    for med in [('MED-001','Paracetamol','0.50','50','20'),
                ('MED-002','Amoxicillin','4.00','25','10'),
                ('MED-003','Meloxicam','12.50','2','5'),
                ('MED-004','Ivermectin','9.00','3','8'),
                ('MED-005','Doxycycline','5.50','4','10')]:
        s.save_medicine(*med)
    # 10 completed normal visits and two completed emergency visits, using distinct time slots/vets.
    # The final completed bill mirrors the prototype's RM165.00 member emergency scenario.
    s.data['counters']['APP']=187
    for i in range(11):
        emergency=i==10
        vet=VETS[i%3]; slot=SLOTS[i//3]
        pet=f'PET-{102+i}'
        service=list(SERVICES)[i%4]
        a=s.book(pet,today,slot,service,vet,emergency)
        aid=a['id']
        if not emergency:s.set_status(aid,'Checked-In')
        s.set_status(aid,'In Treatment',vet)
        s.set_status(aid,'Completed',notes='Demo visit completed.')
        total=s.bill_totals(aid)['total']
        if i==4: continue # unpaid bill
        p=s.pay(aid,rm(total//2 if i==5 else total))
        s.export_receipt(p['id'])
    a=s.book('PET-101',today,SLOTS[0],'General Consultation',VETS[0],True)
    s.set_status(a['id'],'In Treatment',VETS[0])
    s.dispense(a['id'],'MED-002','10')
    s.set_status(a['id'],'Completed',notes='Fictional emergency visit completed.')
    s.export_receipt(s.pay(a['id'],'50.00')['id'])
    s.export_receipt(s.pay(a['id'],'115.00')['id'])
    # Match the original prototype's three prominent waiting/scheduled rows.
    a=s.book('PET-113',today,SLOTS[0],'General Consultation',VETS[0],True)
    s.data['counters']['APP']=201
    b=s.book('PET-102',today,SLOTS[0],'Vaccination',VETS[0])
    c=s.book('PET-108',today,SLOTS[0],'General Consultation',VETS[1])
    s.set_status(c['id'],'Checked-In')
    s.export_report(today)
    s.data["demo_date"] = today
    s.save()


def open_store(directory, demo=False):
    """Seed only a new directory; stage the seed before making it visible."""
    directory = Path(directory).resolve()
    if demo and not directory.exists():
        directory.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
            stage = Path(tmp) / "demo"
            populate_demo(ClinicStore(stage))
            # Do not replace an existing destination or mix sample and real data.
            if directory.exists():
                raise ValueError("Clinic directory appeared while preparing demo data. Restart the app.")
            stage.rename(directory)
    return ClinicStore(directory)


class VCMSGUI:
    def __init__(self, root, store):
        self.root = root
        self.root.title("PawVet Veterinary Centre - Management System (VCMS)")
        self.root.geometry("1100x700")
        self.root.configure(bg=BG)
        self.store = store
        self.root.minsize(1050, 680)
        self.root.protocol("WM_DELETE_WINDOW", self.handle_exit)

        self.setup_styles()

        # Application Header
        header_frame = tk.Frame(self.root, bg=NAVY)
        header_frame.pack(fill=tk.X, side=tk.TOP)

        tk.Label(
            header_frame,
            text="🐾  PawVet Veterinary Clinic Management System",
            font=(FONT, 18, "bold"),
            fg="white",
            bg=NAVY
        ).pack(pady=(12, 0))

        tk.Label(
            header_frame,
            text="Registration  •  Appointments  •  Billing & Inventory",
            font=(FONT, 9),
            fg="#bee3f8",
            bg=NAVY
        ).pack(pady=(0, 12))

        # Exit button (top-right corner of the header)
        btn_exit = self.make_button(header_frame, "Exit System", RED, "#9b2c2c", self.handle_exit)
        btn_exit.place(relx=1.0, x=-15, y=15, anchor="ne")

        # Thin accent stripe under the header
        tk.Frame(self.root, bg=ORANGE, height=4).pack(fill=tk.X, side=tk.TOP)

        # Tabbed Layout Manager
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        # Build Main Task Windows
        self.build_registration_tab()
        self.build_appointment_tab()
        self.build_billing_inventory_tab()
        self.build_inventory_tab()
        self.build_reports_tab()
        self.refresh_appointments()
        self.refresh_inventory()
        self.refresh_bills()
        self.refresh_receipts()
        self.refresh_owner_directory()
        # Show the real sample profile, not a hardcoded registration form.
        pets = self.store.data["pets"]
        if pets:
            self.load_pet("PET-101" if "PET-101" in pets else next(iter(pets)))
        else:
            self.handle_clear_form()
        demo_date = self.store.data.get("demo_date")
        today = datetime.now().date().isoformat()
        if demo_date and not any(a["date"] == today for a in self.store.data["appointments"].values()):
            self.fill(self.ent_report_date, demo_date)
        self.refresh_reports()

    # ---------- Styling helpers ----------
    def setup_styles(self):
        """One place for all ttk look-and-feel settings."""
        style = ttk.Style()
        style.theme_use("clam")  # built-in theme that looks cleaner than the default

        style.configure(".", font=(FONT, 10), background=BG, foreground=TEXT)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)

        # Panels
        style.configure("TLabelframe", background=BG, bordercolor=BORDER)
        style.configure("TLabelframe.Label", background=BG, foreground=NAVY, font=(FONT, 10, "bold"))

        # Tabs
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(18, 8), font=(FONT, 10, "bold"), background="#e2e8f0", foreground=GREY)
        style.map("TNotebook.Tab", background=[("selected", BG)], foreground=[("selected", BLUE)])

        # Inputs
        style.configure("TEntry", padding=5, fieldbackground="white", bordercolor=BORDER)
        style.configure("TCombobox", padding=5, bordercolor=BORDER)
        style.map("TCombobox", fieldbackground=[("readonly", "white")])
        style.configure("TRadiobutton", background=BG)

        # Standard buttons
        style.configure("TButton", padding=(10, 6), background="#e2e8f0", bordercolor=BORDER)
        style.map("TButton", background=[("active", "#cbd5e0")])

        # Table
        style.configure("Treeview", rowheight=28, background="white", fieldbackground="white", bordercolor=BORDER)
        style.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", "white")])
        style.configure("Treeview.Heading", background=NAVY, foreground="white", font=(FONT, 10, "bold"), padding=6)
        style.map("Treeview.Heading", background=[("active", BLUE)])

        # Named label styles (used with style="...")
        style.configure("Section.TLabel", font=(FONT, 12, "bold"), foreground=BLUE)
        style.configure("Value.TLabel", font=(FONT, 10, "bold"))
        style.configure("Danger.TLabel", font=(FONT, 10, "bold"), foreground=RED)
        style.configure("Info.TLabel", font=(FONT, 10, "bold"), foreground=BLUE)
        style.configure("Total.TLabel", font=(FONT, 11, "bold"), foreground=NAVY)
        style.configure("TotalValue.TLabel", font=(FONT, 14, "bold"), foreground=GREEN)

    def make_button(self, parent, text, color, hover, command=None):
        """Flat coloured button with a simple hover effect."""
        btn = tk.Button(
            parent, text=text, bg=color, fg="white",
            activebackground=hover, activeforeground="white",
            font=(FONT, 10, "bold"), relief="flat", bd=0,
            padx=15, pady=8, cursor="hand2", command=command
        )
        btn.bind("<Enter>", lambda e: btn.config(bg=hover))
        btn.bind("<Leave>", lambda e: btn.config(bg=color))
        return btn

    # ---------- Task 1 ----------
    def build_registration_tab(self):
        """Task 1: Owner and Pet Registration Window"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  1. Registration  ")

        # Form Container
        form_frame = ttk.LabelFrame(tab, text=" Registration Form ", padding=20)
        form_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)

        # Owner Section
        ttk.Label(form_frame, text="👤  Owner Information", style="Section.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 10))

        ttk.Label(form_frame, text="Owner ID:").grid(row=1, column=0, sticky="e", padx=5, pady=6)
        self.ent_owner_id = ttk.Entry(form_frame, width=22)
        self.ent_owner_id.grid(row=1, column=1, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Full Name:").grid(row=1, column=2, sticky="e", padx=5, pady=6)
        self.ent_owner_name = ttk.Entry(form_frame, width=28)
        self.ent_owner_name.grid(row=1, column=3, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Contact No:").grid(row=2, column=0, sticky="e", padx=5, pady=6)
        self.ent_contact = ttk.Entry(form_frame, width=22)
        self.ent_contact.grid(row=2, column=1, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Membership:").grid(row=2, column=2, sticky="e", padx=5, pady=6)
        self.var_membership = tk.StringVar(value="Non-Member")
        radio_frame = ttk.Frame(form_frame)
        radio_frame.grid(row=2, column=3, sticky="w", padx=5)
        ttk.Radiobutton(radio_frame, text="Member (10% Disc)", variable=self.var_membership, value="Member").pack(side=tk.LEFT, padx=(0, 15))
        ttk.Radiobutton(radio_frame, text="Non-Member", variable=self.var_membership, value="Non-Member").pack(side=tk.LEFT)

        # Separator Line
        ttk.Separator(form_frame, orient="horizontal").grid(row=3, column=0, columnspan=4, sticky="ew", pady=15)

        # Pet Section
        ttk.Label(form_frame, text="🐶  Pet Information", style="Section.TLabel").grid(row=4, column=0, columnspan=4, sticky="w", pady=(0, 10))

        ttk.Label(form_frame, text="Pet ID:").grid(row=5, column=0, sticky="e", padx=5, pady=6)
        self.ent_pet_id = ttk.Entry(form_frame, width=22)
        self.ent_pet_id.grid(row=5, column=1, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Pet Name:").grid(row=5, column=2, sticky="e", padx=5, pady=6)
        self.ent_pet_name = ttk.Entry(form_frame, width=28)
        self.ent_pet_name.grid(row=5, column=3, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Species:").grid(row=6, column=0, sticky="e", padx=5, pady=6)
        self.cb_species = ttk.Combobox(form_frame, values=["Dog", "Cat", "Bird", "Rabbit", "Exotic"], width=19, state="readonly")
        self.cb_species.grid(row=6, column=1, sticky="w", padx=5, pady=6)
        self.cb_species.set("Dog")

        ttk.Label(form_frame, text="Age (Years):").grid(row=6, column=2, sticky="e", padx=5, pady=6)
        self.ent_pet_age = ttk.Entry(form_frame, width=28)
        self.ent_pet_age.grid(row=6, column=3, sticky="w", padx=5, pady=6)

        ttk.Label(form_frame, text="Medical Notes:").grid(row=7, column=0, sticky="ne", padx=5, pady=6)
        self.txt_history = tk.Text(
            form_frame, height=4, width=62, font=(FONT, 10),
            relief="solid", bd=1, highlightthickness=0, padx=5, pady=5
        )
        self.txt_history.grid(row=7, column=1, columnspan=3, sticky="w", padx=5, pady=6)

        # Action Buttons
        btn_frame = ttk.Frame(form_frame)
        btn_frame.grid(row=8, column=0, columnspan=4, pady=20)

        self.make_button(btn_frame, "Register Owner & Pet", BLUE, "#2c5282", self.handle_registration).pack(side=tk.LEFT, padx=10)
        self.make_button(btn_frame, "New / Clear Form", GREY, "#4a5568", self.handle_clear_form).pack(side=tk.LEFT, padx=10)
        search_frame = ttk.Frame(form_frame)
        search_frame.grid(row=9, column=0, columnspan=4, pady=(0, 10))
        ttk.Button(search_frame, text="Search Owner ID", command=self.handle_search_owner).pack(side=tk.LEFT, padx=5)
        ttk.Button(search_frame, text="Update Owner Only", command=self.handle_update_owner).pack(side=tk.LEFT, padx=5)
        ttk.Button(search_frame, text="Search Pet ID", command=self.handle_search_pet).pack(side=tk.LEFT, padx=5)
        ttk.Button(search_frame, text="Update Owner & Pet", command=lambda: self.handle_registration(True)).pack(side=tk.LEFT, padx=5)
        # Keep the original form; add compact record selectors beneath its actions.
        directory = ttk.Frame(form_frame)
        directory.grid(row=10, column=0, columnspan=4, sticky="w", pady=(0, 8))
        ttk.Label(directory, text="Existing owner:").pack(side=tk.LEFT, padx=(0, 5))
        self.cb_owner = ttk.Combobox(directory, state="readonly", width=27)
        self.cb_owner.pack(side=tk.LEFT, padx=(0, 10))
        self.cb_owner.bind("<<ComboboxSelected>>", self.handle_select_owner)
        ttk.Label(directory, text="Pet:").pack(side=tk.LEFT, padx=(0, 5))
        self.cb_owner_pet = ttk.Combobox(directory, state="readonly", width=23)
        self.cb_owner_pet.pack(side=tk.LEFT, padx=(0, 8))
        self.cb_owner_pet.bind("<<ComboboxSelected>>", self.handle_select_owner_pet)
        ttk.Button(directory, text="Add Pet", command=self.handle_add_pet_for_owner).pack(side=tk.LEFT)


    # ---------- Task 2 ----------
    def build_appointment_tab(self):
        """Task 2: Appointment Scheduling & Emergency Management Window"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  2. Appointments & Emergency  ")

        # Left Panel: Booking Controls
        left_panel = ttk.LabelFrame(tab, text=" Schedule Booking / Emergency Triage ", padding=15)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=10, pady=10)

        ttk.Label(left_panel, text="Pet ID:").grid(row=0, column=0, sticky="w", pady=6)
        self.ent_app_pet = ttk.Entry(left_panel, width=22)
        self.ent_app_pet.grid(row=0, column=1, sticky="w", pady=6)

        ttk.Label(left_panel, text="Veterinarian:").grid(row=1, column=0, sticky="w", pady=6)
        self.cb_vet = ttk.Combobox(left_panel, values=VETS, width=19, state="readonly")
        self.cb_vet.grid(row=1, column=1, sticky="w", pady=6)
        self.cb_vet.set("Dr. Lee (Surgery)")

        ttk.Label(left_panel, text="Date (YYYY-MM-DD):").grid(row=2, column=0, sticky="w", pady=6)
        self.ent_app_date = ttk.Entry(left_panel, width=22)
        self.ent_app_date.grid(row=2, column=1, sticky="w", pady=6)
        self.ent_app_date.insert(0, datetime.now().date().isoformat())

        ttk.Label(left_panel, text="30-Min Time Slot:").grid(row=3, column=0, sticky="w", pady=6)
        self.cb_slot = ttk.Combobox(left_panel, values=SLOTS, width=19, state="readonly")
        self.cb_slot.grid(row=3, column=1, sticky="w", pady=6)
        self.cb_slot.set("09:00 AM")

        ttk.Label(left_panel, text="Service Type:").grid(row=4, column=0, sticky="w", pady=6)
        self.cb_service = ttk.Combobox(left_panel, values=list(SERVICES), width=19, state="readonly")
        self.cb_service.grid(row=4, column=1, sticky="w", pady=6)
        self.cb_service.set("General Consultation")

        # Emergency Triage Highlight Box (Use padx/pady for tk.LabelFrame)
        em_frame = tk.LabelFrame(left_panel, text=" 🚨 Triage Protocol ", bg="#fff5f5", fg=RED, font=(FONT, 10, "bold"), padx=10, pady=10)
        em_frame.grid(row=5, column=0, columnspan=2, sticky="ew", pady=15)

        self.var_emergency = tk.BooleanVar(value=False)
        chk_em = tk.Checkbutton(
            em_frame, text="URGENT: Emergency Walk-in Patient", variable=self.var_emergency,
            bg="#fff5f5", fg=RED, activebackground="#fff5f5", activeforeground=RED,
            selectcolor="white", font=(FONT, 10, "bold")
        )
        chk_em.pack(anchor="w")

        btn_book = self.make_button(left_panel, "Confirm Appointment / Priority Triage", ORANGE, "#c05621", self.handle_booking)
        btn_book.grid(row=6, column=0, columnspan=2, sticky="ew", pady=10)

        # Right Panel: Queue Live Treeview
        right_panel = ttk.LabelFrame(tab, text=" Live Appointment & Triage Queue ", padding=10)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        columns = ("app_id", "pet_id", "vet", "slot", "service", "status")
        table_app = ttk.Frame(right_panel)
        table_app.pack(fill=tk.BOTH, expand=True)
        self.tree_app = ttk.Treeview(table_app, columns=columns, show="headings", height=12)

        self.tree_app.heading("app_id", text="App ID")
        self.tree_app.heading("pet_id", text="Pet ID")
        self.tree_app.heading("vet", text="Veterinarian")
        self.tree_app.heading("slot", text="Date / Time")
        self.tree_app.heading("service", text="Service")
        self.tree_app.heading("status", text="Status")

        self.tree_app.column("app_id", width=70, anchor="center")
        self.tree_app.column("pet_id", width=70, anchor="center")
        self.tree_app.column("vet", width=80)
        self.tree_app.column("slot", width=145, anchor="center")
        self.tree_app.column("service", width=115)
        self.tree_app.column("status", width=90, anchor="center")

        # Row colours: emergency rows stand out in red, checked-in rows in green
        self.tree_app.tag_configure("emergency", background="#fed7d7", foreground=RED)
        self.tree_app.tag_configure("checkedin", background="#c6f6d5", foreground=GREEN)
        self.tree_app.tag_configure("closed", foreground=GREY)

        scroll_app = ttk.Scrollbar(table_app, orient="vertical", command=self.tree_app.yview)
        self.tree_app.configure(yscrollcommand=scroll_app.set)
        scroll_app.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_app.pack(fill=tk.BOTH, expand=True)

        btn_action_frame = ttk.Frame(right_panel)
        btn_action_frame.pack(fill="x", pady=(10, 0))

        ttk.Button(btn_action_frame, text="Check In", command=lambda: self.handle_set_status("Checked-In")).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_action_frame, text="In Treatment", command=lambda: self.handle_set_status("In Treatment")).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_action_frame, text="Completed", command=lambda: self.handle_set_status("Completed")).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_action_frame, text="Cancel Booking", command=self.handle_cancel_booking).pack(side=tk.RIGHT, padx=5)
        edit_frame = ttk.Frame(right_panel)
        edit_frame.pack(fill="x", pady=(5, 0))
        ttk.Button(edit_frame, text="Load Selected into Form", command=self.handle_load_appointment).pack(side=tk.LEFT, padx=5)
        ttk.Button(edit_frame, text="Reschedule Selected", command=self.handle_reschedule).pack(side=tk.LEFT, padx=5)

    # ---------- Task 3 ----------
    def build_billing_inventory_tab(self):
        """Task 3: Billing & Medicine Inventory Dispensing Window"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  3. Billing & Dispensing  ")

        bill_bar = ttk.Frame(tab, padding=(15, 8))
        bill_bar.pack(fill=tk.X)
        ttk.Label(bill_bar, text="Appointment / Bill:", style="Section.TLabel").pack(side=tk.LEFT, padx=(0, 10))
        self.cb_bill = ttk.Combobox(bill_bar, state="readonly", width=36)
        self.cb_bill.pack(side=tk.LEFT)
        self.cb_bill.bind("<<ComboboxSelected>>", self.refresh_bill_display)
        self.lbl_bill_status = ttk.Label(bill_bar, text="No bill selected")
        self.lbl_bill_status.pack(side=tk.LEFT, padx=12)
        main_frame = ttk.Frame(tab, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Left Column: Medicine Dispensing & Stock Verification
        left_col = ttk.LabelFrame(main_frame, text=" Medicine Inventory & Dispensing ", padding=15)
        left_col.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)

        ttk.Label(left_col, text="Select Medicine:").grid(row=0, column=0, sticky="w", pady=6)
        self.cb_med = ttk.Combobox(left_col, values=[], width=36, state="readonly")
        self.cb_med.grid(row=0, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_col, text="Quantity to Dispense:").grid(row=1, column=0, sticky="w", pady=6)
        self.ent_disp_qty = ttk.Entry(left_col, width=15)
        self.ent_disp_qty.grid(row=1, column=1, sticky="w", pady=6, padx=(10, 0))

        btn_add_med = self.make_button(left_col, "Verify Stock & Add to Bill", BLUE, "#2c5282", self.handle_add_medicine)
        btn_add_med.grid(row=2, column=0, columnspan=2, pady=10, sticky="ew")

        # Inventory Warning Box (Use padx/pady for tk.LabelFrame)
        alert_box = tk.LabelFrame(left_col, text=" Inventory Alert Console ", bg="#fffaf0", fg=ORANGE, font=(FONT, 10, "bold"), padx=10, pady=10)
        alert_box.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=10)

        self.lbl_disp_alert = tk.Label(alert_box, text="", font=("Consolas", 10), fg="#c05621", bg="#fffaf0", justify="left")
        self.lbl_disp_alert.pack(anchor="w")

        # Right Column: Itemized Financial Calculator
        right_col = ttk.LabelFrame(main_frame, text=" Financial Checkout & Billing ", padding=15)
        right_col.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=5, pady=5)

        ttk.Label(right_col, text="Consultation Fee (RM):").grid(row=0, column=0, sticky="e", pady=4)
        self.lbl_val_cons = ttk.Label(right_col, text="0.00", style="Value.TLabel")
        self.lbl_val_cons.grid(row=0, column=1, sticky="w", pady=4, padx=(10, 0))

        ttk.Label(right_col, text="Emergency Surcharge (RM):").grid(row=1, column=0, sticky="e", pady=4)
        self.lbl_val_sur = ttk.Label(right_col, text="0.00", style="Danger.TLabel")
        self.lbl_val_sur.grid(row=1, column=1, sticky="w", pady=4, padx=(10, 0))

        ttk.Label(right_col, text="Medicine Total (RM):").grid(row=2, column=0, sticky="e", pady=4)
        self.lbl_val_med = ttk.Label(right_col, text="0.00", style="Value.TLabel")
        self.lbl_val_med.grid(row=2, column=1, sticky="w", pady=4, padx=(10, 0))

        ttk.Label(right_col, text="10% Membership Discount (RM):").grid(row=3, column=0, sticky="e", pady=4)
        self.lbl_val_disc = ttk.Label(right_col, text="0.00", style="Info.TLabel")
        self.lbl_val_disc.grid(row=3, column=1, sticky="w", pady=4, padx=(10, 0))

        ttk.Separator(right_col, orient="horizontal").grid(row=4, column=0, columnspan=2, sticky="ew", pady=10)

        ttk.Label(right_col, text="NET BILL TOTAL (RM):", style="Total.TLabel").grid(row=5, column=0, sticky="e", pady=6)
        self.lbl_val_net = ttk.Label(right_col, text="0.00", style="TotalValue.TLabel")
        self.lbl_val_net.grid(row=5, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(right_col, text="Payment Received (RM):").grid(row=6, column=0, sticky="e", pady=6)
        self.ent_pay_amt = ttk.Entry(right_col, width=15, font=(FONT, 10, "bold"))
        self.ent_pay_amt.grid(row=6, column=1, sticky="w", pady=6, padx=(10, 0))

        btn_pay = self.make_button(right_col, "Process Payment & Save Receipt", GREEN, "#22543d", self.handle_payment)
        btn_pay.grid(row=8, column=0, columnspan=2, sticky="ew", pady=15)
        ttk.Label(right_col, text="Outstanding Balance (RM):").grid(row=7, column=0, sticky="e", pady=6)
        self.lbl_balance = ttk.Label(right_col, text="0.00", style="Danger.TLabel")
        self.lbl_balance.grid(row=7, column=1, sticky="w", padx=(10, 0))

    # ---------- Task 4 ----------
    def build_inventory_tab(self):
        """Task 4: Medicine Inventory Management Window"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  4. Medicine Inventory  ")

        # Left Panel: Medicine Details Form
        left_panel = ttk.LabelFrame(tab, text=" Medicine Details ", padding=15)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=10, pady=10)

        ttk.Label(left_panel, text="Medicine ID:").grid(row=0, column=0, sticky="w", pady=6)
        self.ent_med_id = ttk.Entry(left_panel, width=22)
        self.ent_med_id.grid(row=0, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_panel, text="Medicine Name:").grid(row=1, column=0, sticky="w", pady=6)
        self.ent_med_name = ttk.Entry(left_panel, width=22)
        self.ent_med_name.grid(row=1, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_panel, text="Unit Price (RM):").grid(row=2, column=0, sticky="w", pady=6)
        self.ent_med_price = ttk.Entry(left_panel, width=22)
        self.ent_med_price.grid(row=2, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_panel, text="Stock Quantity:").grid(row=3, column=0, sticky="w", pady=6)
        self.ent_med_stock = ttk.Entry(left_panel, width=22)
        self.ent_med_stock.grid(row=3, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_panel, text="Minimum Stock Level:").grid(row=4, column=0, sticky="w", pady=6)
        self.ent_med_min = ttk.Entry(left_panel, width=22)
        self.ent_med_min.grid(row=4, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Label(left_panel, text="Tip: click a row in the table to edit it.", foreground=GREY).grid(row=5, column=0, columnspan=2, sticky="w", pady=(10, 0))

        btn_save_med = self.make_button(left_panel, "Add / Update Medicine", BLUE, "#2c5282", self.handle_save_medicine)
        btn_save_med.grid(row=6, column=0, columnspan=2, sticky="ew", pady=15)

        # Right Panel: Stock List + Alert Console
        right_panel = ttk.LabelFrame(tab, text=" Medicine Stock List ", padding=10)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        columns = ("med_id", "name", "price", "stock", "min_level", "status")
        table_med = ttk.Frame(right_panel)
        table_med.pack(fill=tk.BOTH, expand=True)
        self.tree_med = ttk.Treeview(table_med, columns=columns, show="headings", height=10)

        self.tree_med.heading("med_id", text="Medicine ID")
        self.tree_med.heading("name", text="Name")
        self.tree_med.heading("price", text="Unit Price (RM)")
        self.tree_med.heading("stock", text="Stock")
        self.tree_med.heading("min_level", text="Min Level")
        self.tree_med.heading("status", text="Status")

        self.tree_med.column("med_id", width=90, anchor="center")
        self.tree_med.column("name", width=140)
        self.tree_med.column("price", width=100, anchor="center")
        self.tree_med.column("stock", width=60, anchor="center")
        self.tree_med.column("min_level", width=80, anchor="center")
        self.tree_med.column("status", width=70, anchor="center")

        # Low-stock rows are highlighted in orange
        self.tree_med.tag_configure("low", background="#feebc8", foreground="#c05621")

        scroll_med = ttk.Scrollbar(table_med, orient="vertical", command=self.tree_med.yview)
        self.tree_med.configure(yscrollcommand=scroll_med.set)
        scroll_med.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_med.pack(fill=tk.BOTH, expand=True)
        self.tree_med.bind("<<TreeviewSelect>>", self.handle_select_medicine)

        # Inventory Alert Console (Use padx/pady for tk.LabelFrame)
        alert_box = tk.LabelFrame(right_panel, text=" Inventory Alert Console ", bg="#fff5f5", fg=RED, font=(FONT, 10, "bold"), padx=10, pady=10)
        alert_box.pack(fill="x", pady=(10, 0))

        self.lbl_inv_alert = tk.Label(alert_box, text="", font=("Consolas", 10), fg=RED, bg="#fff5f5", justify="left")
        self.lbl_inv_alert.pack(anchor="w")


    # ---------- Task 5 ----------
    def build_reports_tab(self):
        """Task 5: Daily Summary Report & Receipt Window"""
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="  5. Reports & Receipts  ")

        # Left Panel: Daily Summary Report
        left_panel = ttk.LabelFrame(tab, text=" Daily Summary Report ", padding=15)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        ttk.Label(left_panel, text="Report Date (YYYY-MM-DD):").grid(row=0, column=0, sticky="w", pady=6)
        self.ent_report_date = ttk.Entry(left_panel, width=15)
        self.ent_report_date.grid(row=0, column=1, sticky="w", pady=6, padx=(10, 0))
        self.ent_report_date.insert(0, datetime.now().date().isoformat())

        self.report_labels = {}
        ttk.Separator(left_panel, orient="horizontal").grid(row=1, column=0, columnspan=2, sticky="ew", pady=10)

        ttk.Label(left_panel, text="Total Completed Appointments:").grid(row=2, column=0, sticky="e", pady=5)
        self.report_labels["completed"] = ttk.Label(left_panel, text="0", style="Value.TLabel")
        self.report_labels["completed"].grid(row=2, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(left_panel, text="Total Emergency Cases:").grid(row=3, column=0, sticky="e", pady=5)
        self.report_labels["emergencies"] = ttk.Label(left_panel, text="0", style="Danger.TLabel")
        self.report_labels["emergencies"].grid(row=3, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(left_panel, text="Total Completed Treatments:").grid(row=4, column=0, sticky="e", pady=5)
        self.report_labels["treatments"] = ttk.Label(left_panel, text="0", style="Value.TLabel")
        self.report_labels["treatments"].grid(row=4, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(left_panel, text="Total Payments Collected (RM):").grid(row=5, column=0, sticky="e", pady=5)
        self.report_labels["payments"] = ttk.Label(left_panel, text="0", style="TotalValue.TLabel")
        self.report_labels["payments"].grid(row=5, column=1, sticky="w", pady=5, padx=(10, 0))

        ttk.Label(left_panel, text="Total Outstanding Balances (RM):").grid(row=6, column=0, sticky="e", pady=5)
        self.report_labels["outstanding"] = ttk.Label(left_panel, text="0", style="Danger.TLabel")
        self.report_labels["outstanding"].grid(row=6, column=1, sticky="w", pady=5, padx=(10, 0))

        btn_report = self.make_button(left_panel, "Generate & Save Daily Report", GREEN, "#22543d", self.handle_generate_report)
        btn_report.grid(row=7, column=0, columnspan=2, sticky="ew", pady=20)
        self.ent_report_date.bind("<Return>", self.refresh_reports)
        self.ent_report_date.bind("<FocusOut>", self.refresh_reports)
        ttk.Label(left_panel, text="Outstanding balances are calculated as of the selected date.", wraplength=300).grid(row=8, column=0, columnspan=2, sticky="w")

        # Right Panel: Receipt Preview
        right_panel = ttk.LabelFrame(tab, text=" Receipt Preview ", padding=15)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=10, pady=10)

        receipt_bar = ttk.Frame(right_panel)
        receipt_bar.pack(fill=tk.X, pady=(0, 6))
        self.cb_receipt = ttk.Combobox(receipt_bar, state="readonly", width=16)
        self.cb_receipt.pack(side=tk.LEFT)
        self.cb_receipt.bind("<<ComboboxSelected>>", self.show_receipt)
        ttk.Button(receipt_bar, text="Export Selected", command=self.handle_export_receipt).pack(side=tk.LEFT, padx=8)
        receipt_body = ttk.Frame(right_panel)
        receipt_body.pack(fill=tk.BOTH, expand=True)
        self.txt_receipt = tk.Text(receipt_body, height=22, width=44, font=("Consolas", 10), bg="white", relief="solid", bd=1, padx=10, pady=10, wrap="word")
        receipt_scroll = ttk.Scrollbar(receipt_body, orient="vertical", command=self.txt_receipt.yview)
        self.txt_receipt.configure(yscrollcommand=receipt_scroll.set)
        receipt_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.txt_receipt.pack(fill=tk.BOTH, expand=True)
        self.txt_receipt.config(state="disabled")


    # ---------- Connected GUI callbacks ----------
    def action(self, action):
        try:
            return action()
        except (ValueError, KeyError, OSError) as error:
            messagebox.showerror("VCMS", str(error), parent=self.root)
            return None

    @staticmethod
    def fill(entry, value):
        entry.delete(0, tk.END)
        entry.insert(0, str(value))

    def refresh_owner_directory(self, owner_id=None):
        owners = self.store.data["owners"]
        options = [f"{oid} | {o['name']}" for oid, o in sorted(owners.items())]
        self.cb_owner.config(values=options)
        selected = next((v for v in options if v.split(" | ", 1)[0] == owner_id), "")
        self.cb_owner.set(selected)
        pets = [f"{pid} | {p['name']}" for pid, p in sorted(self.store.data["pets"].items())
                if p["owner_id"] == owner_id]
        self.cb_owner_pet.config(values=pets)
        self.cb_owner_pet.set("")

    def load_owner(self, owner_id):
        o = self.store.data["owners"].get(owner_id)
        if not o:
            raise ValueError("Owner not found.")
        for entry, key in ((self.ent_owner_id, "id"), (self.ent_owner_name, "name"),
                           (self.ent_contact, "phone")):
            self.fill(entry, o[key])
        self.var_membership.set(o["membership"])
        self.refresh_owner_directory(owner_id)
        return o

    def load_pet(self, pet_id):
        p = self.store.data["pets"].get(pet_id)
        if not p:
            raise ValueError("Pet not found.")
        self.load_owner(p["owner_id"])
        for entry, key in ((self.ent_pet_id, "id"), (self.ent_pet_name, "name"), (self.ent_pet_age, "age")):
            self.fill(entry, p[key])
        self.cb_species.set(p["species"])
        self.txt_history.delete("1.0", tk.END)
        self.txt_history.insert("1.0", p["history"])
        self.cb_owner_pet.set(f"{p['id']} | {p['name']}")
        self.fill(self.ent_app_pet, p["id"])

    def clear_pet_fields(self):
        self.fill(self.ent_pet_id, self.store.next_registration_id("PET"))
        self.ent_pet_name.delete(0, tk.END)
        self.ent_pet_age.delete(0, tk.END)
        self.txt_history.delete("1.0", tk.END)
        self.cb_species.set("Dog")
        self.cb_owner_pet.set("")

    def handle_select_owner(self, event=None):
        def operation():
            oid = self.cb_owner.get().split(" | ", 1)[0]
            self.load_owner(oid)
            pets = [p for p in self.store.data["pets"].values() if p["owner_id"] == oid]
            if pets:
                self.load_pet(sorted(pets, key=lambda p: p["id"])[0]["id"])
            else:
                self.clear_pet_fields()
        self.action(operation)

    def handle_select_owner_pet(self, event=None):
        self.action(lambda: self.load_pet(self.cb_owner_pet.get().split(" | ", 1)[0]))

    def handle_add_pet_for_owner(self):
        def operation():
            self.load_owner(identifier(self.ent_owner_id.get()))
            self.clear_pet_fields()
        self.action(operation)

    def handle_registration(self, update=False):
        def operation():
            owner_id = self.ent_owner_id.get().strip() or self.store.next_registration_id("OWN")
            pet_id = self.ent_pet_id.get().strip() or self.store.next_registration_id("PET")
            p = self.store.register(owner_id, self.ent_owner_name.get(),
                self.ent_contact.get(), self.var_membership.get(), pet_id,
                self.ent_pet_name.get(), self.cb_species.get(), self.ent_pet_age.get(),
                self.txt_history.get("1.0", "end-1c"), update)
            self.load_pet(p["id"])
            messagebox.showinfo("Registration", f"Pet {p['id']} {'updated' if update else 'registered'} successfully.")
        self.action(operation)

    def handle_search_owner(self):
        def operation():
            oid = identifier(self.ent_owner_id.get())
            self.load_owner(oid)
            pets = [p for p in self.store.data["pets"].values() if p["owner_id"] == oid]
            if pets:
                # Preserve the selected linked pet when looking up the same owner.
                pid = self.ent_pet_id.get().strip().upper()
                self.load_pet(pid if any(p["id"] == pid for p in pets) else sorted(pets, key=lambda p: p["id"])[0]["id"])
            else:
                self.clear_pet_fields()
            messagebox.showinfo("Owner found", "Registered pets:\n" + ("\n".join(p["id"] + " - " + p["name"] for p in pets) or "None"))
        self.action(operation)

    def handle_update_owner(self):
        def operation():
            owner = self.store.update_owner(self.ent_owner_id.get(), self.ent_owner_name.get(),
                self.ent_contact.get(), self.var_membership.get())
            pid = self.ent_pet_id.get().strip().upper()
            self.refresh_owner_directory(owner["id"])
            if pid in self.store.data["pets"] and self.store.data["pets"][pid]["owner_id"] == owner["id"]:
                self.cb_owner_pet.set(f"{pid} | {self.store.data['pets'][pid]['name']}")
            messagebox.showinfo("Owner updated", f"Owner {owner['id']} saved.")
        self.action(operation)

    def handle_search_pet(self):
        self.action(lambda: self.load_pet(identifier(self.ent_pet_id.get())))

    def handle_clear_form(self):
        self.fill(self.ent_owner_id, self.store.next_registration_id("OWN"))
        self.ent_owner_name.delete(0, tk.END)
        self.ent_contact.delete(0, tk.END)
        self.var_membership.set("Non-Member")
        self.refresh_owner_directory()
        self.clear_pet_fields()

    def selected_app(self):
        selected = self.tree_app.selection()
        if not selected:
            raise ValueError("Select an appointment in the queue.")
        return selected[0]

    def choose_vet(self, date, slot, exclude=None):
        available = self.store.available_vets(date, slot, exclude)
        vet = self.cb_vet.get()
        if vet in available:
            return vet
        if not available:
            alternatives = self.store.available_slots(date, exclude)
            messagebox.showwarning("No veterinarian available", "Choose another time slot or cancel this request. Available slots:\n"
                + (", ".join(alternatives) if alternatives else "None on this date. Choose another date."))
            return None
        choice = available[0]
        if messagebox.askyesno("Alternative veterinarian", f"Selected veterinarian is unavailable. Book with {choice} at {slot}?"):
            self.cb_vet.set(choice)
            return choice
        messagebox.showinfo("Booking unchanged", "Choose another time slot or veterinarian, or leave the booking unchanged.")
        return None

    def handle_booking(self):
        def operation():
            date = date_string(self.ent_app_date.get().strip())
            slot = self.cb_slot.get()
            emergency = self.var_emergency.get()
            vet = self.cb_vet.get() if emergency else self.choose_vet(date, slot)
            if not vet:
                return
            app = self.store.book(self.ent_app_pet.get(), date, slot, self.cb_service.get(), vet, emergency)
            self.refresh_appointments(app["id"])
            self.refresh_reports()
            messagebox.showinfo("Booking confirmed", f"{app['id']} {'queued as an emergency' if emergency else 'scheduled'}.")
        self.action(operation)

    def handle_load_appointment(self):
        def operation():
            a = self.store.data["appointments"][self.selected_app()]
            self.fill(self.ent_app_pet, a["pet_id"])
            self.fill(self.ent_app_date, a["date"])
            self.cb_vet.set(a["vet"] or VETS[0])
            self.cb_slot.set(a["slot"] or SLOTS[0])
            self.cb_service.set(a["service"])
            self.var_emergency.set(a["emergency"])
        self.action(operation)

    def handle_reschedule(self):
        def operation():
            aid = self.selected_app()
            a = self.store.data["appointments"][aid]
            if a["status"] not in WAITING or a["emergency"]:
                raise ValueError("Only scheduled or checked-in normal appointments may be rescheduled.")
            if identifier(self.ent_app_pet.get()) != a["pet_id"]:
                raise ValueError("Load the selected appointment before rescheduling; the pet cannot be changed.")
            date, slot = date_string(self.ent_app_date.get().strip()), self.cb_slot.get()
            vet = self.choose_vet(date, slot, aid)
            if not vet:
                return
            if messagebox.askyesno("Reschedule", f"Reschedule {aid} to {date}, {slot}, {vet}?"):
                self.store.reschedule(aid, date, slot, self.cb_service.get(), vet)
                self.refresh_appointments(aid)
        self.action(operation)

    def handle_set_status(self, new_status):
        def operation():
            aid = self.selected_app()
            a = self.store.data["appointments"][aid]
            vet = None
            notes = ""
            if new_status == "In Treatment" and a["emergency"]:
                free = [v for v in VETS if v not in self.store.busy_vets()]
                if not free:
                    raise ValueError("All veterinarians are treating patients. Wait until one is free.")
                vet = self.cb_vet.get() if self.cb_vet.get() in free else free[0]
                if not messagebox.askyesno("Allocate emergency", f"Assign {aid} to {vet}?"):
                    return
            if new_status == "Completed":
                if a["status"] != "In Treatment":
                    raise ValueError("Only appointments in treatment can be completed.")
                notes = simpledialog.askstring("Treatment record", "Enter treatment notes (optional):", parent=self.root)
                if notes is None:
                    return
            self.store.set_status(aid, new_status, vet, notes)
            self.refresh_appointments(aid)
            self.refresh_bills(aid if aid in self.store.data["bills"] else None)
            self.refresh_reports()
        self.action(operation)

    def handle_cancel_booking(self):
        def operation():
            aid = self.selected_app()
            if messagebox.askyesno("Cancel Booking", f"Cancel appointment {aid}?"):
                self.store.set_status(aid, "Cancelled")
                self.refresh_appointments(aid)
        self.action(operation)

    def refresh_appointments(self, select=None):
        children = self.tree_app.get_children()
        if children:
            self.tree_app.delete(*children)
        apps = self.store.data["appointments"]
        waiting_ids = [a["id"] for a in self.store.queue(datetime.now().date().isoformat())]
        others = sorted((a for a in apps.values() if a["id"] not in waiting_ids),
                        key=lambda a: (a["date"], a["slot"], a["id"]))
        ordered = [apps[i] for i in waiting_ids] + others
        for a in ordered:
            status = a["status"]
            tags = ("closed",) if status in ("Completed", "Cancelled") else ("emergency",) if a["emergency"] else ("checkedin",) if status == "Checked-In" else ()
            slot = a["slot"] or "Walk-in"
            self.tree_app.insert("", "end", iid=a["id"], values=(a["id"], a["pet_id"],
                    a["vet"].split(" (")[0] if a["vet"] else "Unassigned", a["date"] + " " + slot,
                    a["service"], status), tags=tags)
        if select and self.tree_app.exists(select):
            self.tree_app.selection_set(select)
            self.tree_app.see(select)

    def selected_bill(self):
        aid = self.cb_bill.get().split(" | ")[0]
        if aid not in self.store.data["bills"]:
            raise ValueError("Select an appointment in the billing dropdown. Start treatment first.")
        return aid

    def refresh_bills(self, select=None):
        current = select or self.cb_bill.get().split(" | ")[0]
        options = [f"{aid} | {b['pet_id']} | {self.store.bill_totals(aid)['status']}"
                   for aid, b in reversed(list(self.store.data["bills"].items()))]
        self.cb_bill.config(values=options)
        matching = next((s for s in options if s.split(" | ")[0] == current), "")
        self.cb_bill.set(matching or (options[0] if options else ""))
        self.refresh_bill_display()

    def refresh_bill_display(self, event=None):
        aid = self.cb_bill.get().split(" | ")[0]
        b = self.store.data["bills"].get(aid)
        if not b:
            for lbl in (self.lbl_val_cons, self.lbl_val_sur, self.lbl_val_med, self.lbl_val_disc, self.lbl_val_net, self.lbl_balance):
                lbl.config(text="0.00")
            self.lbl_bill_status.config(text="No bill selected")
            return
        t = self.store.bill_totals(aid)
        for lbl, val in ((self.lbl_val_cons, b["service_cents"]), (self.lbl_val_sur, b["surcharge_cents"]),
                         (self.lbl_val_med, t["medicine"]), (self.lbl_val_disc, -b["discount_cents"]),
                         (self.lbl_val_net, t["total"]), (self.lbl_balance, t["balance"])):
            lbl.config(text=rm(val))
        self.lbl_bill_status.config(text=f"{b['id']} | {t['status']} | Paid RM {rm(t['paid'])}")

    def handle_add_medicine(self):
        def operation():
            aid = self.selected_bill()
            if not self.cb_med.get():
                raise ValueError("Select a medicine first.")
            cost = self.store.dispense(aid, self.cb_med.get().split(":")[0], self.ent_disp_qty.get())
            self.refresh_inventory()
            self.refresh_bills(aid)
            self.refresh_reports()
            messagebox.showinfo("Dispensed", f"Medicine added to {aid}. Charge RM {rm(cost)}.")
        self.action(operation)

    def handle_payment(self):
        def operation():
            aid = self.selected_bill()
            p = self.store.pay(aid, self.ent_pay_amt.get())
            self.ent_pay_amt.delete(0, tk.END)
            self.refresh_bills(aid)
            self.refresh_receipts(p["id"])
            self.refresh_reports()
            try:
                path = self.store.export_receipt(p["id"])
                messagebox.showinfo("Payment recorded", f"{p['id']} saved to:\n{path}\nOutstanding RM {rm(p['balance'])}")
            except OSError as exc:
                messagebox.showwarning("Payment saved", f"Payment successfully recorded, but receipt export failed. Re-export from Reports & Receipts.\n{exc}")
        self.action(operation)

    def handle_select_medicine(self, event=None):
        selected = self.tree_med.selection()
        if selected:
            m = self.store.data["inventory"][selected[0]]
            for entry, val in zip((self.ent_med_id, self.ent_med_name, self.ent_med_price,
                                  self.ent_med_stock, self.ent_med_min),
                                 (m["id"], m["name"], rm(m["price"]), m["stock"], m["minimum"])):
                self.fill(entry, val)

    def handle_save_medicine(self):
        def operation():
            mid = identifier(self.ent_med_id.get())
            if mid in self.store.data["inventory"] and not messagebox.askyesno("Update record", f"Update existing medicine {mid}?"):
                return
            m = self.store.save_medicine(mid, self.ent_med_name.get(), self.ent_med_price.get(),
                                         self.ent_med_stock.get(), self.ent_med_min.get())
            self.refresh_inventory()
            self.tree_med.selection_set(m["id"])
            messagebox.showinfo("Inventory updated", f"{m['id']} saved.")
        self.action(operation)

    def refresh_inventory(self):
        children = self.tree_med.get_children()
        if children:
            self.tree_med.delete(*children)
        for m in self.store.data["inventory"].values():
            low = m["stock"] < m["minimum"]
            self.tree_med.insert("", "end", iid=m["id"],
                values=(m["id"], m["name"], rm(m["price"]), m["stock"], m["minimum"], "LOW" if low else "OK"),
                tags=("low",) if low else ())
        self.refresh_inventory_alert()
        self.refresh_medicine_dropdown()

    def refresh_medicine_dropdown(self):
        current_id = self.cb_med.get().split(":")[0]
        options = [f"{m['id']}: {m['name']} (Stock: {m['stock']}{' [LOW]' if m['stock'] < m['minimum'] else ''})"
                   for m in self.store.data["inventory"].values()]
        self.cb_med.config(values=options)
        self.cb_med.set(next((s for s in options if s.split(":")[0] == current_id), options[0] if options else ""))

    def refresh_inventory_alert(self):
        lows = [m for m in self.store.data["inventory"].values() if m["stock"] < m["minimum"]]
        if lows:
            prefix = "INVENTORY ALERT" if len(lows) >= 3 else "LOW STOCK WARNING"
            message = f"{prefix}: {len(lows)} medicine(s) below minimum.\n" + "\n".join(
                f"- {m['name']} ({m['id']}): {m['stock']} left (Min: {m['minimum']})" for m in lows[:5])
            if len(lows) > 5:
                message += f"\n… and {len(lows)-5} more (see inventory table)."
        else:
            message = "All medicines meet the minimum stock level." if self.store.data["inventory"] else "No medicine records. Add medicines in Tab 4."
        self.lbl_inv_alert.config(text=message)
        self.lbl_disp_alert.config(text=message)

    def refresh_reports(self, event=None):
        try:
            r = self.store.daily_report(self.ent_report_date.get().strip())
        except ValueError:
            return
        for key, lbl in self.report_labels.items():
            lbl.config(text=rm(r[key]) if key in ("payments", "outstanding") else str(r[key]))

    def handle_generate_report(self):
        def operation():
            date = date_string(self.ent_report_date.get().strip())
            self.refresh_reports()
            path = self.store.export_report(date)
            messagebox.showinfo("Daily Report Saved", str(path))
        self.action(operation)

    def refresh_receipts(self, select=None):
        ids = list(reversed(self.store.data["payments"]))
        current = select or self.cb_receipt.get()
        self.cb_receipt.config(values=ids)
        self.cb_receipt.set(current if current in ids else ids[0] if ids else "")
        self.show_receipt()

    def show_receipt(self, event=None):
        receipt = self.cb_receipt.get()
        text = self.store.receipt_text(receipt) if receipt in self.store.data["payments"] else "No receipts yet. Process a payment in Tab 3."
        self.txt_receipt.config(state="normal")
        self.txt_receipt.delete("1.0", tk.END)
        self.txt_receipt.insert("1.0", text)
        self.txt_receipt.config(state="disabled")

    def handle_export_receipt(self):
        def operation():
            receipt = self.cb_receipt.get()
            if receipt not in self.store.data["payments"]:
                raise ValueError("No receipt selected.")
            path = self.store.export_receipt(receipt)
            messagebox.showinfo("Receipt Saved", str(path))
        self.action(operation)

    def handle_exit(self):
        if messagebox.askyesno("Exit VCMS", "Are you sure you want to exit the system?"):
            self.root.destroy()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="PawVet VCMS Full System (single-user local application)")
    parser.add_argument("--data-dir", type=Path, help="Directory for your own clinic data (no automatic sample records)")
    parser.add_argument("--empty", action="store_true", help="Use a separate empty clinic instead of the demonstration")
    args = parser.parse_args()
    root = tk.Tk()
    try:
        directory = args.data_dir or Path(__file__).resolve().parent / ("VCMS_Empty_v1_2" if args.empty else "VCMS_Data_v1_2")
        app = VCMSGUI(root, open_store(directory, demo=(args.data_dir is None and not args.empty)))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        messagebox.showerror("VCMS startup failed", str(exc), parent=root)
        root.destroy()
    else:
        root.mainloop()
