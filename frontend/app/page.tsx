'use client';
import dynamic from 'next/dynamic';
const Dashboard=dynamic(()=>import('../components/Dashboard'),{
 ssr:false,
 loading:()=> <div className="sr-loading" role="status"><img width={48} height={48} src="/favicon.svg?v=2" alt=""/>Loading Route Optimizer…</div>
});
export default function Page(){return <Dashboard/>}
