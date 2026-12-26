'use client';
import { useUiText } from 'components/Language';
import type { JSX } from 'react';
import Card from 'components/card';

interface StatCardProps {
  icon: JSX.Element;
  title: string;
  value: string | number;
  subtitle?: string;
}

const StatCard = ({ icon, title, value, subtitle }: StatCardProps) => {
  const uiText = useUiText();
  return (
    <Card extra="!flex-row flex-grow items-center rounded-[20px]">
      <div className="ml-[18px] flex h-[90px] w-auto flex-row items-center">
        <div className="flex h-[40px] w-[40px] items-center justify-center rounded-full bg-lightPrimary dark:bg-navy-700">
          <span className="flex items-center text-brand-500 dark:text-white">
            {icon}
          </span>
        </div>
      </div>
      <div className="ml-4 flex w-auto flex-col justify-center">
        <p className="font-dm text-sm font-medium text-gray-600">{uiText(title)}</p>
        <h4 className="text-2xl font-bold text-navy-700 dark:text-white">
          {value}
        </h4>
        {subtitle && (
          <p className="text-xs text-gray-400">{uiText(subtitle)}</p>
        )}
      </div>
    </Card>
  );
};

export default StatCard;
