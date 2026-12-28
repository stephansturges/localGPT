import asyncio
import unittest
from localgpt.research_reads import collect

A,B,C,D = ['https://'+host+'.example/story' for host in 'abcd']

class Reads(unittest.IsolatedAsyncioTestCase):
    async def drive(self, primary=(A,B), reserves=(C,D), *, bad=(), duplicates=(),
                    blocked=(), can_spend=True, allow=True):
        self.opened=[]
        self.accepted=[]
        self.active=self.peak=0
        self.detail={}
        async def read(url):
            self.opened.append(url)
            self.active+=1
            self.peak=max(self.peak,self.active)
            try:
                await asyncio.sleep(.01 if url==A else .001)
                if url in bad:raise ValueError('unavailable')
                return url
            finally:self.active-=1
        def accept(url,result):
            if isinstance(result,Exception) or result in duplicates:return False
            self.accepted.append(result)
            return True
        attempted=await collect(primary,reserves,read=read,accept=accept,blocked=lambda u:u in blocked,
            time_left=lambda:can_spend,check=lambda:None,detail=self.detail,allow_parallel=allow)
        self.assertEqual(self.opened,attempted)
        self.assertEqual(self.active,0)
        self.assertLessEqual(len(attempted),3)
        self.assertLessEqual(len(self.accepted),2)

    async def test_parallel_preserves_selection_order(self):
        await self.drive()
        self.assertEqual(self.peak,2)
        self.assertEqual(self.accepted,[A,B])
        self.assertEqual(self.opened,[A,B])

    async def test_same_host_and_browser_serial(self):
        await self.drive(primary=(A,A+'2'))
        self.assertEqual(self.peak,1)
        await self.drive(allow=False)
        self.assertEqual(self.peak,1)

    async def test_failed_or_duplicate_gets_one_spare(self):
        for opts in ({'bad':(A,)},{'duplicates':(A,)}):
            await self.drive(**opts)
            self.assertEqual(self.accepted,[B,C])
            self.assertTrue(self.detail['reserve_helped'])
        await self.drive(bad=(A,B,C))
        self.assertEqual(self.opened,[A,B,C])
        self.assertFalse(self.detail['reserve_helped'])

    async def test_no_out_of_budget_or_blocked_spare(self):
        await self.drive(can_spend=False,bad=(A,))
        self.assertEqual(self.opened,[A,B])
        await self.drive(blocked=(C,D),bad=(A,))
        self.assertEqual(self.opened,[A,B])
        await self.drive(blocked=(C,),reserves=(C,A,B,D),bad=(B,))
        self.assertEqual(self.accepted,[A,D])
        await self.drive(primary=())
        self.assertFalse(self.opened)

    async def test_cancel_drains_network_tasks_and_skips_reserve(self):
        ready=asyncio.Event()
        pending=set()
        seen=[]
        async def read(url):
            seen.append(url)
            pending.add(url)
            if len(pending)==2:ready.set()
            try:await asyncio.sleep(30)
            finally:pending.remove(url)
        task=asyncio.create_task(collect([A,B],[C],read=read,accept=lambda *a:self.fail('unexpected write'),
            time_left=lambda:True,blocked=lambda u:False,check=lambda:None,detail={}))
        await asyncio.wait_for(ready.wait(),1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):await task
        self.assertFalse(pending)
        self.assertEqual(seen,[A,B])

    async def test_lease_change_during_read_prevents_write(self):
        alive=True
        class Lost(Exception):pass
        async def read(url):
            nonlocal alive
            alive=False
            return url
        def check():
            if not alive:raise Lost()
        with self.assertRaises(Lost):
            await collect([A,B],[C],read=read,accept=lambda *a:self.fail('unexpected write'),
                time_left=lambda:True,blocked=lambda u:False,check=check,detail={})
