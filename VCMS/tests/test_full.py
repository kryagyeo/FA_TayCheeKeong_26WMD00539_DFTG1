import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from VCMS_Full_System_v1_2 import ClinicStore, VCMSGUI, VETS, SLOTS, tk, open_store

TODAY=datetime.now().date().isoformat()

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=ClinicStore(self.tmp.name)
        for pet in ('P1','P2','P3','P4'):
            self.s.register('O1','Owner','0123456789','Member',pet,pet,'Dog','4','')
        self.s.save_medicine('M1','Example Medicine','4.00','15','10')
    def reject(self, fn, *args):
        import copy
        before=copy.deepcopy(self.s.data)
        with self.assertRaises(ValueError): fn(*args)
        self.assertEqual(before,self.s.data)
    def test_registration_reload(self):
        self.reject(self.s.register,'O1','Owner','0123456789','Member','P1','P1','Dog','4','')
        self.s.register('O1','Updated','0123456789','Non-Member','P1','P1','Dog','4','note',True)
        loaded=ClinicStore(self.tmp.name)
        self.assertEqual(loaded.data['owners']['O1']['name'],'Updated')
        self.assertEqual(len(loaded.data['pets']),4)
    def test_appointments(self):
        a=self.s.book('P1',TODAY,SLOTS[0],'General Consultation',VETS[0])
        self.reject(self.s.book,'P2',TODAY,SLOTS[0],'Vaccination',VETS[0])
        self.assertEqual(self.s.available_vets(TODAY,SLOTS[0]),list(VETS[1:]))
        b=self.s.book('P2',TODAY,SLOTS[0],'Vaccination',VETS[1])
        self.reject(self.s.reschedule,b['id'],TODAY,SLOTS[0],'Vaccination',VETS[0])
        self.s.reschedule(b['id'],TODAY,SLOTS[1],'Vaccination',VETS[0])
        self.s.set_status(a['id'],'Checked-In')
        self.s.set_status(a['id'],'In Treatment')
        em=self.s.book('P3',TODAY,SLOTS[0],'General Consultation',VETS[0],True)
        em2=self.s.book('P4',TODAY,SLOTS[0],'General Consultation',VETS[0],True)
        self.reject(self.s.set_status,em['id'],'In Treatment',VETS[0])
        self.reject(self.s.set_status,em2['id'],'In Treatment',VETS[1])
        self.s.set_status(em['id'],'In Treatment',VETS[1])
        self.reject(self.s.set_status,a['id'],'Cancelled')
        self.s.set_status(a['id'],'Completed',None,'Test notes')
        self.assertIn('Test notes',self.s.data['pets']['P1']['history'])
        self.s.set_status(b['id'],'Cancelled')
    def test_billing_and_reports(self):
        a=self.s.book('P1',TODAY,SLOTS[0],'General Consultation',VETS[0],True)
        aid=a['id']
        self.s.set_status(aid,'In Treatment',VETS[0])
        self.reject(self.s.dispense,aid,'M1','16')
        self.s.dispense(aid,'M1','10')
        self.assertEqual(self.s.data['inventory']['M1']['stock'],5)
        self.assertEqual(self.s.bill_totals(aid)['total'],16500)
        self.reject(self.s.pay,aid,'50')
        self.s.set_status(aid,'Completed')
        for amt in ('0','-1','NaN','166','1.001'): self.reject(self.s.pay,aid,amt)
        first=self.s.pay(aid,'50')
        self.assertEqual(first['balance'],11500)
        self.reject(self.s.dispense,aid,'M1','1')
        self.s=ClinicStore(self.tmp.name)
        self.assertEqual(self.s.bill_totals(aid)['status'],'Partially Paid')
        second=self.s.pay(aid,'115')
        self.assertNotEqual(first['id'],second['id'])
        self.assertEqual(self.s.bill_totals(aid)['balance'],0)
        self.reject(self.s.pay,aid,'1')
        self.assertIn('RM 115.00', self.s.export_receipt(first['id']).read_text())
        self.assertIn('Bill Status         : Paid', self.s.export_receipt(second['id']).read_text())
        report=self.s.daily_report(TODAY)
        self.assertEqual(report,{'completed':1,'emergencies':1,'treatments':1,'payments':16500,'outstanding':0})
        self.assertIn('RM 165.00',self.s.export_report(TODAY).read_text())
    def test_failed_save_rolls_back(self):
        before=self.s.data['inventory']['M1'].copy()
        with patch.object(self.s,'save',side_effect=OSError('disk full')):
            with self.assertRaises(OSError): self.s.save_medicine('M1','Changed','1','1','1')
        self.assertEqual(self.s.data['inventory']['M1'],before)
    def test_owner_and_pet_update(self):
        self.s.update_owner("O1","New Owner","0001234567","Non-Member")
        self.assertEqual(self.s.data["owners"]["O1"]["membership"],"Non-Member")
        self.s.register("O1","New Owner","0001234567","Non-Member","P5","Pet 5","Cat","5","History")
        self.assertEqual(len(self.s.data["pets"]),5)
        self.reject(self.s.update_owner,"O2","Other","0001234567","Member")
        self.reject(self.s.register,"O1","Wrong","0001234567","Member","P6","Pet 6","Cat","5","")
        self.reject(self.s.register,"O1","New Owner","invalid","Member","P6","Pet 6","Cat","5","")
        self.reject(self.s.register,"O1","New Owner","0001234567","Non-Member","P6","Pet 6","Cat","2.5","")
    def test_all_vets_busy_and_reschedule(self):
        ids=[self.s.book(f"P{i+1}",TODAY,SLOTS[0],"Vaccination",vet)["id"] for i,vet in enumerate(VETS)]
        self.assertEqual(self.s.available_vets(TODAY,SLOTS[0]),[])
        self.assertNotIn(SLOTS[0],self.s.available_slots(TODAY))
        self.reject(self.s.book,"P4",TODAY,SLOTS[0],"Vaccination",VETS[1])
        self.s.set_status(ids[0],"Cancelled")
        self.assertIn(VETS[0],self.s.available_vets(TODAY,SLOTS[0]))
        self.s.reschedule(ids[1],TODAY,SLOTS[1],"Follow-up Consultation",VETS[0])
        self.s=ClinicStore(self.tmp.name)
        self.assertEqual(self.s.data["appointments"][ids[1]]["slot"],SLOTS[1])
    def test_duplicate_checkin_and_fifo(self):
        first=self.s.book("P1",TODAY,SLOTS[0],"General Consultation",VETS[0])
        other=self.s.book("P1",TODAY,SLOTS[1],"Vaccination",VETS[1])
        self.s.set_status(first["id"],"Checked-In")
        self.reject(self.s.set_status,other["id"],"Checked-In")
        late=self.s.book("P2",TODAY,SLOTS[2],"General Consultation",VETS[0])
        early=self.s.book("P3",TODAY,SLOTS[1],"General Consultation",VETS[2])
        self.s.set_status(late["id"],"Checked-In")
        self.s.set_status(early["id"],"Checked-In")
        emergency=self.s.book("P4",TODAY,SLOTS[0],"General Consultation",VETS[0],True)
        self.assertEqual([a["id"] for a in self.s.queue(TODAY)],[emergency["id"],first["id"],early["id"],late["id"]])
        self.reject(self.s.set_status,first["id"],"In Treatment")
        self.s.set_status(emergency["id"],"In Treatment",VETS[2])
        self.s.set_status(first["id"],"In Treatment")
        self.reject(self.s.set_status,early["id"],"In Treatment")
    def test_services_and_discounts(self):
        prices={"General Consultation":5000,"Vaccination":6000,"Minor Treatment":10000,"Follow-up Consultation":3000}
        for i,(service,fee) in enumerate(prices.items()):
            pet=f"P{i+1}"
            a=self.s.book(pet,TODAY,SLOTS[i],service,VETS[0])
            aid=a["id"]; self.s.set_status(aid,"Checked-In"); self.s.set_status(aid,"In Treatment")
            self.assertEqual(self.s.bill_totals(aid)["total"],fee*9//10)
            self.s.set_status(aid,"Completed")
        self.s.update_owner("O1","Owner","0123456789","Non-Member")
        a=self.s.book("P1",TODAY,SLOTS[0],"Minor Treatment",VETS[0],True)
        self.s.set_status(a["id"],"In Treatment",VETS[0])
        self.s.dispense(a["id"],"M1","1")
        self.assertEqual(self.s.bill_totals(a["id"])["total"],18400)
    def test_inventory_warning_threshold_storage(self):
        for med in ("M2","M3","M4"):
            self.s.save_medicine(med,"Demo","0.01","1","2")
        self.assertEqual(sum(m["stock"]<m["minimum"] for m in self.s.data["inventory"].values()),3)
        self.reject(self.s.save_medicine,"M5","Bad","-1","1","1")
        self.reject(self.s.save_medicine,"M5","Bad","1.00","1.5","1")
        self.s.save_medicine("M2","Restocked","0.01","2","2")
        self.s=ClinicStore(self.tmp.name)
        self.assertEqual(sum(m["stock"]<m["minimum"] for m in self.s.data["inventory"].values()),2)
    def test_default_demo_and_no_reseed(self):
        path = Path(self.tmp.name) / 'demo'
        demo = open_store(path, demo=True)
        self.assertEqual(len(demo.data['owners']), 8)
        self.assertEqual(len(demo.data['pets']), 16)
        self.assertEqual(len(demo.data['appointments']), 15)
        self.assertEqual(len(demo.data['payments']), 12)
        self.assertEqual(demo.data['pets']['PET-101']['name'], 'Rex')
        self.assertEqual(demo.next_registration_id('OWN'), 'OWN-509')
        self.assertEqual(demo.next_registration_id('PET'), 'PET-117')
        self.assertEqual(demo.bill_totals('APP-198')['balance'], 0)
        self.assertEqual(demo.daily_report(TODAY)['completed'], 12)
        self.assertEqual(len(list((path / 'receipts').glob('*.txt'))), 12)
        demo.register('OWN-509','New Owner','0001234567','Member','PET-117','New Pet','Cat','2','')
        before = demo.path.read_bytes()
        reopened = open_store(path, demo=True)
        self.assertEqual(reopened.path.read_bytes(), before)
        self.assertEqual(reopened.next_registration_id('OWN'), 'OWN-510')
        self.assertEqual(reopened.next_registration_id('PET'), 'PET-118')
        empty = open_store(Path(self.tmp.name)/'empty')
        self.assertEqual(empty.data['owners'], {})
        self.assertEqual(empty.next_registration_id('OWN'), 'OWN-501')

    def test_gui(self):
        root=tk.Tk(); root.withdraw()
        try:
            app=VCMSGUI(root,self.s); root.update_idletasks(); root.update()
            self.assertEqual(len(app.notebook.tabs()),5)
            for tab in app.notebook.tabs():
                app.notebook.select(tab); root.update_idletasks(); root.update()
            self.assertEqual(len(app.tree_med.get_children()),1)
            app.fill(app.ent_app_pet,'P1')
            app.fill(app.ent_app_date,TODAY)
            app.cb_vet.set(VETS[0]); app.cb_slot.set(SLOTS[0]); app.cb_service.set('General Consultation')
            with patch('tkinter.messagebox.showinfo'),patch('tkinter.messagebox.showerror') as err:
                app.handle_booking()
                self.assertEqual(len(app.tree_app.get_children()),1)
                app.handle_set_status('Checked-In'); app.handle_set_status('In Treatment')
                self.assertTrue(app.cb_bill.get().startswith('APP-'))
                app.fill(app.ent_disp_qty,'2'); app.handle_add_medicine()
                with patch('tkinter.simpledialog.askstring',return_value='Example treatment'):
                    app.handle_set_status('Completed')
                app.fill(app.ent_pay_amt,'53'); app.handle_payment()
                assert not err.called, err.call_args_list
                self.assertTrue(app.cb_receipt.get().startswith('RCP-'))
                self.assertIn('Payment Received',app.txt_receipt.get('1.0','end'))
                app.handle_generate_report()
                self.assertTrue((Path(self.tmp.name)/'reports'/f'daily_report_{TODAY}.txt').exists())
        finally: root.destroy()

if __name__=='__main__': unittest.main(verbosity=2)
