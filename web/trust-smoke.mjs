import { chromium } from "playwright-core"
import assert from "node:assert/strict"
const browser=await chromium.launch({channel:"chrome",headless:true})
const base="http://127.0.0.1:8087"
try{
 for(const name of ["vaa1","dao","insurer_assessor","mao1","admin","farmer1"]){
 const page=await browser.newPage({viewport:{width:name==="vaa1"?360:1280,height:860}})
 page.setDefaultTimeout(8000)
 await page.route("**/*",r=>r.request().url().startsWith(base+"/")?r.continue():r.abort())
 page.on("pageerror",e=>{console.log(e.message);process.exitCode=1})
 await page.goto(base+"/portal/")
 await page.fill("#username",name)
 await page.fill("#password",process.env.DEMO_PASSWORD)
 await page.press("#password","Enter")
 await page.waitForSelector(".portal")
 await page.waitForTimeout(850)
 if(name==="insurer_assessor")await page.locator(".trust article button").first().click()
 const body=await page.locator("body").innerText()
 console.log(name,body.slice(0,180),await page.evaluate(()=>document.documentElement.scrollWidth))
 assert(body.includes("DEMO DATA"))
 if(["vaa1","insurer_assessor"].includes(name))assert(body.includes("KV-2026"))
 if(name==="dao")assert(body.includes("River Bend"))
 if(name==="admin"){await page.getByText("District command center",{exact:true}).first().click();await page.getByText("Create calamity alert").waitFor()}
 if(name==="vaa1"){await page.getByText("KV-2026-000001",{exact:false}).first().click();await page.getByText("Start review").first().waitFor()}
 if(name==="farmer1"){await page.getByText("KV-2026-000001").first().click();await page.getByText(/Review hours/).first().waitFor()}
 if(name==="insurer_assessor")await page.locator(".trust img").first().waitFor()
 await page.close()
 }
}finally{await browser.close()}
